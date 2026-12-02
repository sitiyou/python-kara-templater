# Motion studies

Compare eight karaoke motion patterns on one shared lyric fixture with quick notes, held notes, ruby readings, and an independent harmony track. Pick one mechanism that fits your song and test how it behaves across different note lengths before combining effects.

![Eight Japanese karaoke motion studies](../examples/assets/lyric-studies.gif)

This is the original comparison, recorded with the former renderer. Use the visual distinctions below to choose a v2 technique. The gallery commands further down export current Hooks.

## Compare the eight studies

| Study | What it isolates |
| --- | --- |
| `sweep` | Stationary glyphs, timing color sweep, and independent line fades |
| `emphasis` | Timing-relative scale pulse plus a colored copy arriving from above |
| `scatter` | Seeded rotating exits staggered across the end of the row |
| `curve` | Delayed curved glyph copies paired with luminous ribbon trails |
| `writing` | Hidden base text revealed only by the timing front, plus rising dust particles |
| `petals` | Characters and ruby drift away after timing while petals fall on their own lifetimes |
| `echo` | Continuously rising, fading glyph copies while the main baseline stays still |
| `sparkles` | Sparkle particles follow the timing front across already visible text |

## Built-in rules and custom curves

```sh
python -m examples.component_previews pulse-and-drift build/pulse.hook
python -m examples.component_previews exit-scatter-out build/scatter.hook
python -m examples.component_previews sweep-particles build/stars.hook
```

Compare one quick note with the held ending. For emphasis, use a highlight pulse. For the scatter study use a seeded exit and leave the singing window still. A curved ornament can reuse the wave function from [custom animation](custom-animation.md).

## Copies, staggered exits, and reveal-only text

To reveal text as it is sung, give the track a transparent waiting fill and a visible sung fill. Set waiting outline and shadow alpha to zero too if the letter must be completely hidden. For echoes, keep the original on its baseline and animate a translucent copy. [Particles and echoes](../guides/particles.md)

## Independent ornament and text clocks

![Stationary arch with independent exits](../examples/assets/lyric-ornament.gif)

In the original ornament study, the letters exit left to right while the stationary dots disappear in the opposite order. In v2 create each dot with `PathDraw`, use its `end` to set the exit time, and leave the track’s transition unchanged. Increase the final hold if the last dot would otherwise vanish on the row handoff.

## Next steps

- [Write a custom animation](custom-animation.md)
- [Particles, copies and echoes](../guides/particles.md)
- [Animation and timing](../guides/animation.md)
