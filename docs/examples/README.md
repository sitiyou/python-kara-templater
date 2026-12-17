# Example scripts

Choose a template by the effect you want, then run its command from the repository root to export a Hook for your song.

## Compare effects by visual goal

Run `python -m examples.component_previews stipple-wake build/test.hook` from the repository root. Substitute any ID below. The index mixes single components and downloadable gallery recipes with different samples. Try two treatments on the same phrase with the same type size and timing.

| Visual question | IDs to compare | What to watch |
| --- | --- | --- |
| What defines the letters at rest? | `secondary-outline`, `print-register`, `type-soft-shadow`, `dry-ink` | Check open counters against a second rim, misregistered ink, a soft shadow or grain. |
| How do you find the first letter? | `entry-write`, `entry-tracking-in`, `oblique-fold`, `entry-four-way-in` | Check when the opening settles. Pause halfway through the fold to check the ruby pivot. |
| How far into a held note are you? | `highlight-no-wipe`, `highlight-none`, `contour-highlight`, `independent-wipes` | Compare a syllable switch, horizontal wipe, contour trace and separate fill and outline clocks. |
| What moves beyond the strokes? | `decoration-twinkle`, `stipple-wake`, `lyric-echo` | Halfway through a vowel, locate the star burst and fresh dust. Check whether echoes cover the next row. |
| Which letter takes the accent? | `highlight-zoom-pulse`, `sweep-press`, `lyric-badge`, `lyric-fragments` | Compare a sustained zoom, a press at the crossing, a word badge at onset and a split at release. |
| When does the ink clear? | `exit-unwrite`, `post-unwrite`, `post-unwrite-now`, `stipple-dissolve` | Compare row exit, one-glyph lag, immediate erasure and gradual peeling. Follow the final pair and shared ruby. |
| What carries into the next line? | `same-row-morph`, `matching-shapes`, `shape-handoff`, `stipple-morph` | Follow a repeated letter and its reading. Does the rest fade, change shape or regroup from dots? |
| What helps you count in? | `object-group`, `vector-guide`, `cue-placement`, `cue-wipe-stepped` | Compare a grouped shape, inline symbol and stepped cue. Check room above the readings. |
| What stays between captions? | `puzzle-caption`, `object-group` | Watch the [heading and bilingual caption](../guides/objects.md) change while the ornament and meter keep moving. |

## Find an example by its visual goal

- [basic_wipe.py](../../examples/basic_wipe.py) — Soft sweep, scanline, glow and double outline
- [bilingual_tracks.py](../../examples/bilingual_tracks.py) — Two voices in separate regions
- [vertical_and_extrusion.py](../../examples/vertical_and_extrusion.py) — Vertical lyrics with an extruded title
- [wgsl_material.py](../../examples/wgsl_material.py) — Place WGSL ornaments at the measured line position
- [prepared_preview.py](../../examples/prepared_preview.py) — Export separate windows from one prepared scene
- [path_morph.py](../../examples/path_morph.py) — Morph circle, square and star outlines
- [text_morph.py](../../examples/text_morph.py) — Pair glyphs for a phrase transition
- [stipple.py](../../examples/stipple.py) — Use `--effect` for the wake alone. Run the script directly for illustrations and dissolving ink.
- [timed_dissolve.py](../../examples/timed_dissolve.py) — Dissolve two glyphs behind the sweep and finish in order at line end

| Visual goal | Where to start |
| --- | --- |
| Sweep the fill of a lyric with two outlines | [Outline and fill](../guides/karaoke-effects.md) and the `gradient-outline-wipe` gallery example below |
| Coordinate singers, alternating rows and pickups | [Design a song layout](../tutorials/karaoke-design.md) |
| Mark attacks with a symbol or reveal letters through a fixed cut | [Timing and entrance recipes](../tutorials/effect-recipes.md) |
| Compare eight historical motion studies | [Motion studies](../tutorials/lyric-studies.md) |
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
| `ink-dust` | Keep a fine ink rim and lift amber dust from body strokes alone. |
| `mint-unwrite` | Trace pale blue letters on entry, then erase each one as the next turns mint. |
| `print-register` | Offset a red plate behind grainy lettering and draw the readings once. |
| `oblique-fold` | Fold italic units and ruby together. Hold them steady during the slanted wipe. |
| `shape-handoff` | Carry repeated shapes across a gap between two phrases in one row. Morph the remaining letters. |
| `lyric-badge` | Fit a raspberry backplate to the ink of each active word. |
| `sweep-press` | Press the body toward the baseline as the front crosses its centre. Keep the reading still. |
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

Download any gallery script and pass it to `--effect` to apply the style to your own timed ASS file. The gallery page includes the command.

## Next steps

- [Tutorials](../tutorials/README.md)
- [Component previews and gallery combinations](component-coverage.md)
- [Play and render a Hook](../output/hook.md)
