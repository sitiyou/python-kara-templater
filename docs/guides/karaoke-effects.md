# Built-in karaoke effects

Choose the waiting paint, sung paint, motion and ornaments independently. Compare changes on the same short pickup and held note.

<!-- live-example id="contour-highlight" -->

## Start with a karaoke wipe

```python
from dataclasses import replace
from kara_templater import Color, Document, Glow, Scanline, Track, TransitionPreset, WipeHighlight, em

song = Document.load("examples/karaoke.ass")
gold = Color.hex("#ffe09a")
lead = Track(source=song, highlight=WipeHighlight(
    color=gold, feather=em(0.12), scanline=Scanline(width=em(0.16)),
))
```

![Four libplacebo crops compare fixed and proportional edges on 36 and 48 px readings.](../examples/assets/relative-ruby.png)

A relative feather scales with the rendered glyph. A fixed value in script pixels can cover most of a small reading while leaving a sharp edge on the large body. Compare the reading at the same point of the wipe.

## Share a palette across tracks

![Two main-vocal palettes with the same violet harmony over light and dark video.](../examples/assets/track-themes.png)

```python
harmony = replace(lead, size=36, anchor="top",
                  highlight=WipeHighlight(color=Color.hex("#ccadff")))
```

Keep the outline and size hierarchy consistent across verses. A different sung colour can distinguish a second voice even when both are on screen. Check both palettes over the lightest and darkest frames.

![A warm highlight moves through white lettering. Each highlighted syllable grows and settles inside a dark keyline, lavender rim and violet halo.](../examples/assets/soft-front-vocal.gif)

## Choose a highlight mode

![Three synchronized rows show the wipe with a pulse, a steady wipe, and a whole-syllable color change at note onset.](../examples/assets/highlight-motion.gif)

| Look | Setting |
| --- | --- |
| Wait throughout | `highlight=None` |
| Change on onset | `SwitchHighlight(color=gold)` |
| Continuous front | `WipeHighlight(color=gold)` |
| Bounce at pickup | Add `pulse="utopia"` or `"zoom"` |
| Luminous band | Add `scanline=Scanline(...)` to the wipe |
| Stipple wake | Add `wake=StippleWake(...)` to the wipe ([details](effects.md#emit-particles-from-a-wipe-or-a-silhouette)) |
| Dissolve swept ink | Add `dissolve=StippleDissolve(...)` to the wipe ([details](effects.md#emit-particles-from-a-wipe-or-a-silhouette)) |

The scanline lights the glyphs of the current timed unit. It starts at that
unit's onset, including when the glyph pulses. Ruby follows its own timing.

## Add a soft lyric shadow

Set `shadow=Vec2(x, y)` to offset the shadow in canvas pixels. Positive values move it right and down, and negative values move it left and up. Set `shadow_color` to control its colour and opacity. The ruby offset defaults to half the body offset. Use `ruby_shadow` to adjust it separately.

![Hard offset shadow on the left and soft offset shadow on the right, with sharp lyrics and ruby in both samples.](../examples/assets/soft-lyric-shadow.jpg)

For a soft shadow like CSS `text-shadow`, add a copy of the lyric track behind the original. A track's `blur` softens its fill, outline and shadow together. Make the copy's fill and outline transparent, and apply the blur there. Keep the original track on top so its lyrics and wipe stay sharp.

```python
from kara_templater import Scene, Vec2

clear = Color.hex("#00000000")
shadow_layer = replace(
    lead,
    layout_role="overlay",
    color=clear, ruby_color=clear,
    outline_color=clear, ruby_outline_color=clear,
    highlight=None,
    shadow=Vec2(3, 6), shadow_color=Color.hex("#00000080"), blur=7,
)
scene = Scene(width=song.width, height=song.height).add(shadow_layer, lead)
scene.export("build/soft-shadow.hook")
```

`layout_role="overlay"` lets the shadow occupy the same lyric slot. Use `shadow` to adjust its position and `blur` to soften its edge.

Export the [component preview](../examples/component-coverage.md#typography) to see the soft shadow behind the lyrics and ruby during the wipe.

```sh
python -m examples.component_previews type-soft-shadow build/soft-shadow-preview.hook
```

## Entry and exit transitions

```python
lead = replace(lead, transitions=TransitionPreset(
    enter="wave_in", exit="scatter_out", exit_duration=0.35, seed=4))
```

A Python `Track` with no transitions cuts at its display boundaries. Adding `TransitionPreset()` gives it a 0.25-second fade at each end.

| Entry | Exit | Appearance |
| --- | --- | --- |
| `none` | `none` | Plain cut at the display boundaries |
| `fade` | `fade` | Whole-line opacity fade |
| `slide_in` | `slide_out` | Whole-line horizontal slide with opacity |
| `four_way_in()` | — | Lyric units and their readings fade in while sliding from four directions |
| `rise` | `rise` | Whole-line upward drift |
| `char_fade` | `char_fade` | Staggered per-character opacity |
| `char_drip` | `char_drip` | Vertical shear around each character's right edge |
| `spin_flip` | `spin_flip` | Scale and shear around each character's centre |
| `utopia` | `utopia` | Overshooting character entry. Horizontal body glyphs rotate and shrink after their lyric unit finishes with the default `exit_unit="preset"`. |
| `tilt_pop` | — | Tilted, overshooting character entry (entry only) |
| `tracking_in` | `converge_out` | Spread letters settle in; letters pull toward the line centre |
| `wave_in` | `scatter_out` | Staggered upward wave; seeded radial scatter |
| `stretch_in` | `stretch_out` | Horizontal glyph stretch with five fading outline echoes |
| `glow_in` | `glow_out` | Synchronous glow with horizontal echoes and a sharp core layer |
| `write` | `unwrite` | Trace glyph contours and fill them. Reverse the animation from the last glyph on exit. |

Use `TransitionPreset(enter="write", exit="unwrite", enter_duration=0.8, exit_duration=0.8)`
to draw and erase a line around its singing window. `stagger` controls overlap between glyphs.
Ruby follows its body text by default. Use `enter_unit="character"` or
`exit_unit="character"` to stagger ruby separately. The trace follows the contours
stored in the font or lyric symbol, so its path depends on that outline.

Use [PostSweep](effects.md#start-each-exit-on-a-sweep-crossing) to time each exit to the wipe. For example, `exit="unwrite", exit_timing=PostSweep(lag=1)` erases in sweep order and keeps one extra glyph visible.

## Timing decorations and particles

Use `Track.particles` to add seeded stars or petals at note onsets. Choose `size` relative to the glyph and use `ParticlePreset.max_particles` to cap the count per line. See [particles and echoes](particles.md).

## Combinations and output

![Four built-in combinations](../examples/assets/karaoke-builtins.gif)

```sh
python -m examples.component_previews scanline-and-glow build/scanline.hook
```

## Next steps

- [Effect recipes](../tutorials/effect-recipes.md)
- [Colour and materials](materials.md)
- [Animation and timing](animation.md)
