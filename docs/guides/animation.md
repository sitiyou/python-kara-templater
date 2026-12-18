# Animation and timing

Choose a clock first. The row enters during its display window, a syllable changes colour at its note, and an ornament can run on a separate interval.

<!-- live-example id="word-bounce" -->

## Line and syllable motion

Use `TransitionPreset` for row entry and exit, and `WipeHighlight(pulse="zoom", color=...)` for emphasis timed to a note. A long entry should finish before the first difficult syllable. Inspect the fitted display interval on a crowded handoff.

## Scale parameters to note length and font size

Use relative lengths such as `em(0.16)` for the scanline width. A smaller reading receives a proportionally narrower band. For a custom accent covering half a note, take the difference between the segment’s absolute start and end, then multiply by 0.5.

## Built-in animations, timelines and easing

```python
from kara_templater import Keyframe, Motion, PathDraw, Scene, Vec2, VectorPath

scene = Scene(width=320, height=180, end=2)
jump = Motion((Keyframe(0, easing="smooth"), Keyframe(0.25, y=-18, easing="smooth"),
               Keyframe(0.5)))
scene.add(PathDraw(VectorPath.circle(8), 0, 2, position=Vec2(160, 90), motion=jump))
```

Keyframe times are scene seconds. If the dot first appears at 2 seconds, start its movement with `Keyframe(2)`. The first key sets the resting pose. The second raises the dot by 18 pixels. The third returns it to baseline. Easing on a key controls the segment leaving that key. Bind this motion to a `Group` to raise and lower all its children together.

### Straighten letters during an entrance

Attach this motion to a text or path draw. Each glyph straightens in place, so its strokes keep a single contour throughout the transition.

```python
from kara_templater import Color, Keyframe, Motion

settle = Motion((
    Keyframe(0, skew_x=-0.26, fill=Color(213, 232, 255), border=0,
             outline=Color(255, 255, 255), easing="smooth"),
    Keyframe(0.35, fill=Color(47, 76, 122), border=1.5),
))
```

`skew_x` and `skew_y` are shear factors around the local origin. With `skew_x=-0.26`, a point 100 pixels above the origin moves 26 pixels right. Omitted shear factors default to zero.

Set the initial `fill`, `outline` or `border` on the first key if you animate that channel. Later keys keep the previous value when omitted. Use opaque RGB colours and control fades with `opacity`. Set these paint channels on individual draws inside a group. Animated border width requires a screen-space stroke without extrusion, variable blur or custom coverage.

### Bounce words in sequence and reverse the exit

Give each word its own `TextDraw` and start each bounce one frame after the previous one. Move the translation as one object with the last word. Reverse the word order on exit and move the translation out last.

Install Noto Sans CJK JP for this example. Count frames from zero at 30 fps. Set `start` and `leave` to the first frames of the entrance and exit. The `key` helper converts frame numbers to scene seconds.

```python
from dataclasses import replace
from kara_templater import Brush, Keyframe, Motion, Scene, TextDraw, Vec2

fps = 30
scene = Scene(width=800, height=240, fps=fps, end=3)

def add_word(text, x, y, start, leave, trace=False):
    def key(frame, dy, opacity=1):
        return Keyframe(frame / fps, y=dy, opacity=opacity)

    motion = Motion((
        key(start, 19, 0.35), key(start + 1, -2, 0.7),
        key(start + 6, -25), key(start + 11, 0),
        key(start + 13, 4), key(start + 18, -2), key(start + 24, 0),
        key(leave, 0), key(leave + 4, -30, 0.6), key(leave + 7, -26, 0),
    ))
    word = TextDraw(text, start / fps, (leave + 7) / fps, Vec2(x, y),
                    font="Noto Sans CJK JP", size=42, motion=motion)
    if trace:
        for offset in (-6, 0, 6):
            dy = 19 + offset
            faint = Motion((key(start - 2, dy, 0.018 / 3),
                            key(start - 1, dy, 0.052 / 3), key(start, dy, 0)))
            scene.add(replace(word, start=(start - 2) / fps, end=start / fps,
                              brush=Brush(blur=1.65), motion=faint))
    scene.add(word)

for i, text in enumerate(("夜風が", "星を", "運ぶ")):
    add_word(text, (245, 390, 510)[i], 90, 5 + i, 78 - i, trace=(i == 1))
add_word("夜风送来星光", 400, 158, 7, 79)
scene.export("build/word-bounce.hook")
```

Step through the second word on a dark background. Frames 4 and 5 show a faint trace. The sharp word appears at frame 6. Three blurred copies spaced 6 px apart vertically share the opacity and end together when the sharp word appears. Set `trace=False` to isolate the motion.

Negative `y` moves the word up. Each word rises 25 px, overshoots its resting position by 4 px on the way down, then rebounds 2 px. Change the offsets to adjust the bounce height. To change the rhythm, edit the frame numbers and keep keyframes in increasing time order.

### Easing curves

Use linear interpolation for a marker that must advance at a steady rate. For an ornament that almost settles halfway through, attach a knot curve to its starting key. Each pair gives normalised elapsed time and the fraction of the movement completed. The example covers 85% of its travel in the first half.

```python
settle = Motion((Keyframe(0, easing=((0, 0), (0.5, 0.85), (1, 1))),
                 Keyframe(1, x=96)))
scene.add(PathDraw(VectorPath.circle(5), 0, 1, position=Vec2(36, 60), motion=settle))
```

## Author a GPU motion

Register a `ShaderMotion` with a function taking normalised progress and returning an x/y offset in parent-space pixels. Bind it by name with `Motion.shader`. The [spark tutorial](../tutorials/custom-animation.md) implements a repeating sine curve with a single program.

## Keep a cursor moving smoothly through a phrase

Use one draw for the phrase and key its position at the note boundaries. Keeping the same draw alive lets it cross the boundary without fading in again. Repeat a position at both ends of a rest to hold the marker there. For a lyric with uneven character widths, replace the example offsets with the measured syllable positions from [Lay out vocal tracks](tracks.md).

```python
cursor = Motion((Keyframe(0), Keyframe(0.35, x=32), Keyframe(0.65, x=104),
                 Keyframe(0.85, x=104), Keyframe(1.6, x=176)))
scene.add(PathDraw(VectorPath.circle(4), 0, 1.6, position=Vec2(52, 136), motion=cursor))
```

## Sampling and output notes

For a Python-only formula, sample a short interval using `sample_keyframes`. More samples follow a tight bend more closely and increase the number of stored poses. Test the largest bend at playback size. The GPU motion program evaluates the formula directly when the motion fits an offset function.

## Next steps

- [Write a custom animation](../tutorials/custom-animation.md)
- [Colour and materials](materials.md)
- [Animate the highlight](../tutorials/lyric-highlights.md)
