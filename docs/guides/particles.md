# Particles, copies and echoes

Choose between an ornament triggered by the singer and a separate drawing with its own clock. A fixed seed lets you compare the same flight after seeking.

## Emit particles along the lyrics

```python
from kara_templater import Color, Document, Scene, Track, WipeHighlight
song = Document.load("examples/karaoke.ass")
lead = Track(source=song, highlight=WipeHighlight(color=Color.hex("#68d8ff")),
             particles={"kind": "twinkle", "size": 0.4, "seed": 4, "maxParticles": 512})
scene = Scene(width=song.width, height=song.height).add(lead)
```

Try `ripple` for rings, `petal` for falling petals or `snow` for flakes. The default size is 0.4 of the glyph em. The optional `rate` selects emissions per second of sung time. Start with the default onset schedule to hear how short syllables and held vowels differ.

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
python -m examples.component_previews sweep-particles build/stars.hook
```

## Follow objects and create historical copies

For a delayed echo, evaluate the same path a little earlier than the leading copy. For a rigid offset, put both draws in one moving group. On a bend, the first technique traces the path while the second keeps the follower at a fixed displacement from the leader. Compare the two-object and trail previews with the same cubic curve.

```sh
python -m examples.component_previews follow-object build/follower.hook
python -m examples.component_previews trail-path build/trail.hook
python -m examples.component_previews lyric-echo build/echo.hook
```

## Next steps

- [Scene objects and groups](objects.md)
- [Motion studies](../tutorials/lyric-studies.md)
