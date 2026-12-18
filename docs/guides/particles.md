# Particles, copies and echoes

Choose between an ornament triggered by the singer and a separate drawing with its own clock. A fixed seed lets you compare the same flight after seeking.

<!-- live-example id="stipple-wake" -->

## Choose when particles appear

| Trigger | Setting and visible change | Preview ID |
| --- | --- | --- |
| Note onset | Set `Track.particles` to `ParticlePreset("twinkle")` for a burst of stars. | `decoration-twinkle` |
| Wipe front crossing ink | Set `WipeHighlight.wake` to `StippleWake` to lift dust while keeping the strokes. | `stipple-wake` |
| After the front passes | Set `WipeHighlight.dissolve` to `StippleDissolve` to peel away sung ink after a delay. | `stipple-dissolve` |
| Line handoff | `TransitionPreset(morph=0.65, morph_style="stipple")` gathers dots from the outgoing line into the next line in the same row. | `stipple-morph` |

## Emit stars at note onset

```python
from kara_templater import Color, Document, ParticlePreset, Scene, Track, WipeHighlight
song = Document.load("examples/karaoke.ass")
lead = Track(source=song, highlight=WipeHighlight(color=Color.hex("#68d8ff")),
             particles=ParticlePreset("twinkle", seed=4))
scene = Scene(width=song.width, height=song.height).add(lead)
```

Try `ripple` for rings, `petal` for falling petals or `snow` for flakes. The default size is 0.4 of the glyph em. For stars and petals, `rate` scales the number emitted at onset by the note duration. Rings use a fixed stagger. Compare the burst on a short syllable with one on a held vowel.

Set `reserve_lifetime=True` on `ParticlePreset` to reserve the row for each note-triggered flight.

For matte stipple particles that shed along the wipe front (`StippleWake`), peel swept ink away (`StippleDissolve`), or gather into breathing illustrations (`StippleVignette`), see [Emit particles from a wipe or a silhouette](effects.md#emit-particles-from-a-wipe-or-a-silhouette).

## Build a separate ornament

```python
from kara_templater import Keyframe, Motion, PathDraw, Vec2, VectorPath
scene.add(PathDraw(VectorPath.star(4, 8, 3), 0, 0.6, position=Vec2(160, 90),
                   motion=Motion((Keyframe(0), Keyframe(0.6, y=-24, opacity=0)))))
```

This star exists for 0.6 seconds. Anchor its position and birth to a measured lyric when it must move away from one word. Hiding or changing the underlying word then leaves the star on its own trajectory.

## Add onset echoes to lyrics

Use a second `TextDraw` with a short window, an offset and fading opacity for an onset echo. Put it behind the main draw if the original letter should stay sharp. A delayed copy of animated text also needs a delayed motion clock. Compare the stationary and moving layers at the same instant.

```sh
python -m examples.component_previews lyric-echo build/echo.hook
```

## Follow objects and create historical copies

For a delayed echo, evaluate the same path a little earlier than the leading copy. For a rigid offset, place both draws in one group and bind the translation motion to that group. On a bend, the first technique traces the path while the second keeps the follower at a fixed displacement from the leader. Compare the two-object and trail previews with the same cubic curve.

```sh
python -m examples.component_previews follow-object build/follower.hook
python -m examples.component_previews trail-path build/trail.hook
```

## Next steps

- [Scene objects and groups](objects.md)
- [Motion studies](../tutorials/lyric-studies.md)
