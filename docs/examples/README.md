# Example scripts

Run a template from the repository root after installing the package. The animated illustrations show the original designs. The scripts and gallery commands here use the current compiler.

## Find an example by its visual goal

- [basic_wipe.py](../../examples/basic_wipe.py) — Soft sweep, scanline, glow and double outline
- [bilingual_tracks.py](../../examples/bilingual_tracks.py) — Two voices in separate regions
- [vertical_and_extrusion.py](../../examples/vertical_and_extrusion.py) — Vertical lyrics with an extruded title
- [wgsl_material.py](../../examples/wgsl_material.py) — Place WGSL ornaments at the measured line position
- [prepared_preview.py](../../examples/prepared_preview.py) — Export separate windows from one prepared scene
- [path_transform.py](../../examples/path_transform.py) — Morph circle, square and star outlines
- [text_transform.py](../../examples/text_transform.py) — Pair glyphs for a phrase transition

| Visual goal | Where to start |
| --- | --- |
| Sweep the face and both outlines together | [Outline and fill](../guides/karaoke-effects.md) and the `gradient-outline-wipe` gallery example below |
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

[Effect recipes](../tutorials/effect-recipes.md) includes a screen-space slit reveal, an onset marker without a wipe, a typewriter caret and a final glyph that breaks into bands. [Motion studies](../tutorials/lyric-studies.md) compares how these choices read on held notes.

## Count-ins and cues

### Inline bars and independent star lamps

![An inline signal and separate star lamps count down to the lyrics](assets/karaoke-signals.gif)

```sh
python -m examples.component_previews count-in build/count-in.hook
```

Compare inline lamps with a cue placed separately from the body. For a custom icon, add a timed vector draw at the measured row and reserve room for it. [Readings and count-ins](../guides/text-and-cues.md)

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

### Gallery combinations

Build on the same timed phrase to compare two settings, then export the combination as a Hook.

## Run a gallery combination

```sh
python -m examples.component_previews gradient-outline-wipe build/gradient.hook
```

| Example | What to watch |
| --- | --- |
| `scanline-and-glow` | Pause halfway through the last syllable. The two halos share the same blur radius. Adjust the band width or strength to see how much it obscures the letters. |
| `ruby-sweep` | 星 carries the reading ほし and 声 carries こえ. Scrub through the held 声 to compare the sweep on the character and its reading. |
| `sweep-particles` | Each note starts a burst. The fixed seed gives the same flight paths when you replay the scene or seek back to a note. |
| `pulse-and-drift` | Scrub across the attacks at 1.2 and 1.4 seconds, then inspect the horizontal slide after the final note. |
| `count-in` | Seek to 0.8 seconds to see the inline signal. The first sung unit starts at 1.2 seconds; the cue uses the preceding second. |
| `wgsl-ribbon` | Pause with the band over a letter. Change one control at a time, then reset the parameters to compare with the initial rendering. |
| `gradient-paint` | The gradient is defined in local pixels. Watch the edge of one letter through a complete motion cycle; its colour travels with the glyph. |
| `gradient-outline-wipe` | The second outline sits outside the primary stroke. On a held note, inspect the boundary between the unsung fill and the sung gradient. |
| `text-transform` | Each character has a source and a target outline. The source holds through 1.825 seconds and the destination settles at 2.175 seconds. Scrub on either side to see the unchanged endpoints. |

## Next steps

- [Tutorials](../tutorials/README.md)
- [Component previews and gallery combinations](component-coverage.md)
- [Play and render a Hook](../output/hook.md)
