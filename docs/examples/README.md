# Example scripts

Choose a template by the effect you want, then run its command from the repository root to export a Hook for your song.

## Find an example by its visual goal

- [basic_wipe.py](../../examples/basic_wipe.py) — Soft sweep, scanline, glow and double outline
- [bilingual_tracks.py](../../examples/bilingual_tracks.py) — Two voices in separate regions
- [vertical_and_extrusion.py](../../examples/vertical_and_extrusion.py) — Vertical lyrics with an extruded title
- [wgsl_material.py](../../examples/wgsl_material.py) — Place WGSL ornaments at the measured line position
- [prepared_preview.py](../../examples/prepared_preview.py) — Export separate windows from one prepared scene
- [path_morph.py](../../examples/path_morph.py) — Morph circle, square and star outlines
- [text_morph.py](../../examples/text_morph.py) — Pair glyphs for a phrase transition
- [stipple.py](../../examples/stipple.py) — Particle silhouettes, a sweep-front stipple wake, and swept-ink dissolve
- [timed_dissolve.py](../../examples/timed_dissolve.py) — Dissolve two glyphs behind the sweep and finish in order at line end

| Visual goal | Where to start |
| --- | --- |
| Sweep the fill of a lyric with two outlines | [Outline and fill](../guides/karaoke-effects.md) and the `gradient-outline-wipe` gallery example below |
| Coordinate singers, alternating rows and pickups | [Design a song layout](../tutorials/karaoke-design.md) |
| Mark attacks with a symbol or reveal letters through a fixed cut | [Timing and entrance recipes](../tutorials/effect-recipes.md) |
| Compare eight approaches on identical lyrics | [Motion studies](../tutorials/lyric-studies.md) |
| Leave an echo, scatter petals or trail the sweep front | [Particles, copies and echoes](../guides/particles.md) |

## Whole-song templates

### Built-in karaoke combinations

![Four combinations of lyric entrances, timing highlights, and exits](assets/karaoke-builtins.gif)

```sh
python -m kara_templater examples/karaoke.ass build/song.hook --effect examples/basic_wipe.py
python examples/bilingual_tracks.py
```

The CLI passes your document into `build`. Replace the sample ASS with a song to keep the same styling across all its timed lines. Split lead and harmony by event metadata if they share an input file.

### Lead and harmony tracks

The two-track example places a second copy of the fixture in the upper region so you can compare both styles. To assign different lyrics to each singer, follow the [lead and harmony tutorial](../tutorials/karaoke-design.md).

## Custom lyric entrances and timing

### Fixed-cut lyric reveal

![Japanese lyrics slide through invisible cuts from right to left](assets/slit-reveal.gif)

The screen-space cut stays in place while the letter slides beneath it. [Build the slit mask](../tutorials/effect-recipes.md#reveal-a-phrase-from-narrow-openings)

### Karaoke without a color wipe

![A small amber diamond hops between Chinese lyrics over a night street](assets/lyric-no-sweep.gif)

At each onset, switch the whole syllable to amber and move a diamond to its measured position. [Place the marker](../tutorials/effect-recipes.md#mark-timing-without-a-color-wipe)

### More timing and motion scripts

[Effect recipes](../tutorials/effect-recipes.md) includes a screen-space slit reveal, an onset marker without a wipe, a typewriter caret and a final glyph that breaks into bands. [Motion studies](../tutorials/lyric-studies.md) compares pulses, scatter, and echoes on held notes.

## Count-ins and cues

### Compare count-in placement

![An inline signal and separate star lamps count down to the lyrics](assets/karaoke-signals.gif)

```sh
python -m examples.component_previews cue-placement build/cue-placement.hook
```

Run the component example to compare the same signal inline, above, and below the lyric. For a custom icon, add a timed vector draw at the measured row and reserve room for it. [Readings and count-ins](../guides/text-and-cues.md)

### Custom paw-print countdown

Four paw prints appear together before the first note. Each squashes on its own beat and disappears at the end of that beat. In [paw_countdown.py](../../examples/paw_countdown.py), set the position of the first paw and the duration of one step in seconds.

```sh
python -m examples.paw_countdown
```

## Drawings, gradients, and custom shaders

### Word backgrounds and decorations

![Measured lyric ranges with colored backgrounds, cue bars, and sparkles](assets/word-backgrounds.gif)

Read a row’s measured position, place a rectangle behind it, then add bars and sparkles in front. See [scene objects and groups](../guides/objects.md).

### Continuous GPU gradient

![A pink-to-cyan gradient fills the moving lyric](assets/gpu-gradient.gif)

Place a backplate before the text in a group, or register a material and apply it to an individual draw. [Scene objects](../guides/objects.md) · [Colour and materials](../guides/materials.md)

### Common effect combinations

Start your own subtitles from a runnable example in the gallery. Adapt its styling to your lyrics and footage. Open a component preview to inspect a specific behavior.

## Run a gallery combination

```sh
python -m examples.component_previews gradient-outline-wipe build/gradient.hook
```

| Example | When to use it |
| --- | --- |
| `scanline-and-glow` | Make the singing position easy to follow during a held note. Tune the scanline width and strength for your font size. |
| `gradient-outline-wipe` | Highlight sung text with a gradient while keeping edges legible across bright and dark shots. Adapt both outline colours to the footage. |
| `lollipop` | A heavy rounded face, cream rim, hard shadow and a blue-to-pink sweep. Start here for candy-sticker lettering. |
| `coral-italic` | Slanted bold type, a burgundy shadow and a narrow coral sweep. Start here for forward-driving vocals. |
| `porcelain-mincho` | Ivory Mincho, a blurred shadow and a jade gradient. Start here for a soft, quiet look with legible fine strokes. |
| `cyber-neon` | Dark fills framed by glowing cyan tubes that ignite into magenta with a white scanline and onset stroke flash. |
| `sakura-breeze` | Warm Mincho lettering washed in sakura pink with a golden feathered front and note-onset cherry petals. |
| `gold-foil` | Wide-tracked serif lettering, twin gold rims and a tilted metallic champagne foil sweep. |
| `holo-prism` | A custom WGSL holographic sheen revealed through the wipe, with live flow, saturation and sheen sliders. |
| `retro-arcade` | Chunky rounded lettering with comic dual outlines, onset colour switching (`SwitchHighlight`) and note bursts. |
| `winter-frost` | Translucent ice-blue Mincho with a wide feathered aurora sweep, cool halo and drifting snowflakes. |
| `frosted-coral` | Translucent frosted-silver Mincho sweeping into coral-rimmed white with fading optical arc ripples. |

Download the script from a lettering example and pass it to `--effect` to apply the style to your own timed ASS file. The gallery page includes the command.

## Next steps

- [Tutorials](../tutorials/README.md)
- [Component previews and gallery combinations](component-coverage.md)
- [Play and render a Hook](../output/hook.md)
