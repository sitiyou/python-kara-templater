# Motion studies

The historical GIF compares eight karaoke motion patterns on a shared lyric sample with quick notes, held notes, ruby readings, and an independent harmony track. Pick one mechanism that fits your song and test how it behaves across different note lengths before combining effects.

![Eight Japanese karaoke motion studies](../examples/assets/lyric-studies.gif)

<!-- live-example id="decoration-twinkle" -->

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
| `sparkles` | Stars flicker over visible letters and appear to travel with the singing. |

## Compare onset stars with a moving stipple wake

The first three commands approximate the pulse, scatter and sparkle studies. The fourth adds a moving wake for comparison. Each component uses its own sample, so these commands cannot reproduce the historical GIF frame for frame.

`decoration-twinkle` uses `ParticlePreset("twinkle")` to launch stars at note onset. Longer notes can launch more stars at once. `stipple-wake` uses `StippleWake` to emit dust where the moving wipe crosses strokes. Watch where fresh particles appear halfway through a held vowel.

```sh
python -m examples.component_previews highlight-utopia build/pulse.hook
python -m examples.component_previews exit-scatter-out build/scatter.hook
python -m examples.component_previews decoration-twinkle build/stars.hook
python -m examples.component_previews stipple-wake build/wake.hook
```

Compare one quick note with the held ending. For emphasis, use a highlight pulse. For the scatter study use a seeded exit and leave the singing window still. A curved ornament can reuse the wave function from [custom animation](custom-animation.md).

## Copies, staggered exits, and reveal-only text

To reveal text as it is sung, give the track a transparent waiting fill and a visible sung fill. To hide the entire letter, also give the waiting outline and shadow a transparent colour, such as `Color.hex("#00000000")`. For echoes, keep the original on its baseline and animate a translucent copy. [Particles and echoes](../guides/particles.md)

## Independent ornament and text clocks

![Stationary arch with independent exits](../examples/assets/lyric-ornament.gif)

Let the letters exit from left to right and the dots on the arch disappear from right to left. Give each dot its own `PathDraw` and set its `end` time. Preview the handoff to check that the last dot clears before the next line appears.

## Next steps

- [Write a custom animation](custom-animation.md)
- [Particles, copies and echoes](../guides/particles.md)
- [Animation and timing](../guides/animation.md)
