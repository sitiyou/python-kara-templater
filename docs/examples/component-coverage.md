# Component previews and gallery combinations

Open a component preview to see a specific effect. Use the gallery's runnable combinations as starting points for karaoke templates. The tables give the settings and entry points for each component.

## Compare one component

```sh
python -m examples.component_previews entry-wave-in build/wave.hook
```

Try another entry or exit on the same letters. Pause on the front to compare band width or softness. Compare ruby with the body at the same note. The [catalogue](../../docs/examples/components.toml) contains the IDs accepted by the preview script.

The settings below include Python arguments such as `enter="wave_in"` and portable scene fields such as `layout.track.transitions.entry`. The [JavaScript example](../output/hook.md#edit-a-track-in-javascript) shows where these fields go inside a track.

## Entry

| Card | Setting or type |
| --- | --- |
| Cut | [`enter="none"`](../reference/motion.md#transitionpreset) |
| Line fade | [`enter="fade"`](../reference/motion.md#transitionpreset) |
| Rise | [`enter="rise"`](../reference/motion.md#transitionpreset) |
| Slide in | [`enter="slide_in"`](../reference/motion.md#transitionpreset) |
| Slide in from four directions | [`enter=four_way_in()`](../reference/motion.md#transitionpreset) |
| Rising wave | [`enter="wave_in"`](../reference/motion.md#transitionpreset) |
| Close letter spacing | [`enter="tracking_in"`](../reference/motion.md#transitionpreset) |
| Stretch in | [`enter="stretch_in"`](../reference/motion.md#transitionpreset) |
| Glow in | [`enter="glow_in"`](../reference/motion.md#transitionpreset) |
| Utopia | [`enter="utopia"`](../reference/motion.md#transitionpreset) |
| Staggered fade | [`enter="char_fade"`](../reference/motion.md#transitionpreset) |
| Character shear | [`enter="char_drip"`](../reference/motion.md#transitionpreset) |
| Tilt and pop | [`enter="tilt_pop"`](../reference/motion.md#transitionpreset) |
| Spin flip | [`enter="spin_flip"`](../reference/motion.md#transitionpreset) |
| Particle assembly | [`layout.track.transitions.entry = assemble_in`](../reference/tracks.md#track) |
| Starburst | [`layout.track.transitions.entry = sparkle`](../reference/tracks.md#track) |
| Ripples | [`layout.track.transitions.entry = ripple`](../reference/tracks.md#track) |
| Musical notes | [`layout.track.transitions.entry = note`](../reference/tracks.md#track) |
| Petals | [`layout.track.transitions.entry = petal`](../reference/tracks.md#track) |
| Open snowflakes | [`layout.track.transitions.entry = snow`](../reference/tracks.md#track) |
| Solid snowflakes | [`layout.track.transitions.entry = snow_solid`](../reference/tracks.md#track) |

## Exit

| Card | Setting or type |
| --- | --- |
| Cut | [`exit="none"`](../reference/motion.md#transitionpreset) |
| Line fade | [`exit="fade"`](../reference/motion.md#transitionpreset) |
| Rise | [`exit="rise"`](../reference/motion.md#transitionpreset) |
| Slide out | [`exit="slide_out"`](../reference/motion.md#transitionpreset) |
| Stretch out | [`exit="stretch_out"`](../reference/motion.md#transitionpreset) |
| Glow out | [`exit="glow_out"`](../reference/motion.md#transitionpreset) |
| Utopia (exit after each sung unit) | [`exit="utopia"`](../reference/motion.md#transitionpreset) |
| Staggered fade | [`exit="char_fade"`](../reference/motion.md#transitionpreset) |
| Character shear | [`exit="char_drip"`](../reference/motion.md#transitionpreset) |
| Spin flip | [`exit="spin_flip"`](../reference/motion.md#transitionpreset) |
| Radial scatter | [`exit="scatter_out"`](../reference/motion.md#transitionpreset) |
| Converge | [`exit="converge_out"`](../reference/motion.md#transitionpreset) |
| Particle dissolve | [`layout.track.transitions.exit = dissolve_out`](../reference/tracks.md#track) |
| Starburst | [`layout.track.transitions.exit = sparkle`](../reference/tracks.md#track) |
| Ripples | [`layout.track.transitions.exit = ripple`](../reference/tracks.md#track) |
| Musical notes | [`layout.track.transitions.exit = note`](../reference/tracks.md#track) |
| Petals | [`layout.track.transitions.exit = petal`](../reference/tracks.md#track) |
| Open snowflakes | [`layout.track.transitions.exit = snow`](../reference/tracks.md#track) |
| Solid snowflakes | [`layout.track.transitions.exit = snow_solid`](../reference/tracks.md#track) |

## Highlight

| Card | Setting or type |
| --- | --- |
| Steady colour wipe | [`WipeHighlight`](../reference/tracks.md#wipehighlight) |
| Two voices share one word | [`LyricWipe`](../reference/tracks.md#lyricwipe) |
| Change colour at note onset | [`SwitchHighlight`](../reference/tracks.md#switchhighlight) |
| Utopia | [`pulse="utopia"`](../reference/tracks.md#wipehighlight) |
| Zoom on held note | [`pulse="zoom"`](../reference/tracks.md#wipehighlight) |
| Wipe with a note pulse | [`Track / WipeHighlight`](../reference/tracks.md#wipehighlight) |
| Two-colour fill and outline | [`Track / WipeHighlight`](../reference/tracks.md#wipehighlight) |
| Outline flash at note onset | [`Track.stroke_flash`](../reference/tracks.md#track) |
| Soft, tinted wipe front | [`WipeHighlight(feather=…)`](../reference/tracks.md#wipehighlight) |
| Scanline | [`WipeHighlight / Scanline`](../reference/tracks.md#wipehighlight) |
| Utopia pulse with scanline | [`WipeHighlight / Scanline`](../reference/tracks.md#wipehighlight) |
| Zoom with scanline | [`WipeHighlight / Scanline`](../reference/tracks.md#wipehighlight) |

## Decoration

| Card | Setting or type |
| --- | --- |
| Ripples | [`particles=ParticlePreset("ripple")`](../reference/tracks.md#track) |
| Drifting stars | [`particles=ParticlePreset("twinkle")`](../reference/tracks.md#track) |
| Pulsing stars | [`particles=ParticlePreset("twinkle_classic")`](../reference/tracks.md#track) |
| Musical notes | [`particles=ParticlePreset("note")`](../reference/tracks.md#track) |
| Petals | [`particles=ParticlePreset("petal")`](../reference/tracks.md#track) |
| Open snowflakes | [`particles=ParticlePreset("snow")`](../reference/tracks.md#track) |
| Solid snowflakes | [`particles=ParticlePreset("snow_solid")`](../reference/tracks.md#track) |
| Plain wipe | [`particles=None`](../reference/tracks.md#track) |

## Cues

| Card | Setting or type |
| --- | --- |
| Stepped countdown bars | [`Track.cues`](../reference/documents.md#lyriccue) |
| Inline pulsing volume bars | [`Track.cues`](../reference/documents.md#lyriccue) |
| Circular lamps that extinguish in sequence | [`Track.cues`](../reference/documents.md#lyriccue) |
| Inline, above and below the same lyric (`cue-placement`) | [`LyricCue`](../reference/documents.md#lyriccue) |
| Continuous color wipe | [`Track.cues`](../reference/documents.md#lyriccue) |
| Stepped color wipe | [`Track.cues`](../reference/tracks.md#track) |
| Circle icon | [`Track.cues`](../reference/tracks.md#track) |
| Star icon | [`Track.cues`](../reference/tracks.md#track) |
| Petal icon | [`Track.cues`](../reference/tracks.md#track) |
| Text countdown | [`Track.cues`](../reference/tracks.md#track) |

## Paint

| Card | Setting or type |
| --- | --- |
| Gradient across lyric glyphs | [`Gradient`](../reference/paint.md#gradient) |
| Soft highlight halo | [`Glow`](../reference/paint.md#glow) |
| Secondary outline | [`SecondaryOutline`](../reference/paint.md#secondaryoutline) |
| Adjustable colour band | [`PaintInput`](../reference/paint.md#paintinput) |
| Local gradient | [`DrawGradient`](../reference/paint.md#drawgradient) |
| Per-note wipe colours | [`LyricEffect.sung_fill`](../reference/tracks.md#lyriceffect) |
| Shared lyric palette | [`Track / WipeHighlight`](../reference/tracks.md#wipehighlight) |
| Shaded extrusion | [`Brush(extrusion=…)`](../reference/paint.md#extrusion) |
| Animated WGSL material | [`ShaderPaint / MaterialClip`](../reference/paint.md#shaderpaint) |

## Layout

| Card | Setting or type |
| --- | --- |
| Alternating lyric rows | [`Track(rows=2)`](../reference/tracks.md#track) |
| Morph between lyrics in one row | [`TransitionPreset(morph=…)`](../reference/motion.md#transitionpreset) |
| Reflow a line after replacing a word | [`LyricReplacement(layout="reflow")`](../reference/tracks.md#lyricreplacement) |
| Custom timed lyric symbol | [`Track.symbols`](../reference/tracks.md#track), [`LyricSymbol`](../reference/tracks.md#lyricsymbol) |
| Scale lettering and a vector ring together | [`Group`](../reference/scenes.md#group) |

## Typography

| Card | Setting or type |
| --- | --- |
| Sans and serif | [`Track.font`](../reference/tracks.md#track) |
| Font size | [`size`](../reference/tracks.md#track) |
| Regular and bold | [`bold`](../reference/tracks.md#track) |
| Upright and italic | [`italic`](../reference/tracks.md#track) |
| Letter spacing | [`spacing`](../reference/tracks.md#track) |
| Primary outline | [`border`](../reference/tracks.md#track) |
| Blurred lettering | [`blur`](../reference/tracks.md#track) |
| Offset shadow | [`shadow`](../reference/tracks.md#track) |
| Soft offset shadow | [Layer the shadow under the lyrics](../guides/karaoke-effects.md#add-a-soft-lyric-shadow) |
| Horizontal and vertical scale | [`TextDraw.scale`](../reference/scenes.md#textdraw) |

## Sweep

| Card | Setting or type |
| --- | --- |
| Solid-colour scanline | [`Scanline.color`](../reference/tracks.md#scanline) |
| 32 px scanline | [`Scanline.width`](../reference/tracks.md#scanline) |
| Scanline with an 8 px soft edge | [`Scanline.softness`](../reference/tracks.md#scanline) |
| Scanline tint strength | [`Scanline.strength`](../reference/tracks.md#scanline) |
| Feathered wipe edge | [`WipeHighlight.feather`](../reference/tracks.md#wipehighlight) |
| Tilted sweep front | [`WipeHighlight.angle`](../reference/tracks.md#wipehighlight) |
| Right-to-left sweep | [`WipeHighlight.reverse`](../reference/tracks.md#wipehighlight) |
| Scanline on ruby only | [`Scanline(reading_only=True)`](../reference/tracks.md#scanline) |
| Brighten both sides | [`ShaderPaint / MaterialClip`](../reference/paint.md#shaderpaint) |
| Follow the waiting colour | [`ShaderPaint / MaterialClip`](../reference/paint.md#shaderpaint) |
| Follow the sung colour | [`ShaderPaint / MaterialClip`](../reference/paint.md#shaderpaint) |
| Gradient scanline | [`ShaderPaint / MaterialClip`](../reference/paint.md#shaderpaint) |
| Tinted wipe edge | [`WipeHighlight.front_color`](../reference/tracks.md#wipehighlight) |

## Geometry

| Card | Setting or type |
| --- | --- |
| Fast glyph transition | [`Transform`](../reference/scenes.md#transform) |
| Clip and move selected glyph pieces | [`LyricFragment`](../reference/tracks.md#lyricfragment) |
| Hold the endpoint | [`PathDraw`](../reference/scenes.md#pathdraw) |
| Animated rectangular reveal | [`ShaderPaint / MaterialClip`](../reference/paint.md#shaderpaint) |
| Moving path trail | [`VectorPath / ShaderPaint`](../reference/geometry.md#vectorpath) |
| Writing stroke by stroke | [`VectorPath / ShaderPaint`](../reference/geometry.md#vectorpath) |
| Morph between vector silhouettes | [`Transform`](../reference/scenes.md#transform) |
| Reveal from the centre with a WGSL mask | [`ShaderPaint / MaterialClip`](../reference/paint.md#shaderpaint) |
| Shear a triangle by morphing its vertices | [`Transform`](../reference/scenes.md#transform) |
| Reveal through a circular mask | [`ShaderPaint / MaterialClip`](../reference/paint.md#shaderpaint) |

## Motion

| Card | Setting or type |
| --- | --- |
| Rock around a pivot | [`Keyframe.rotation`](../reference/motion.md#keyframe) |
| Vertical oscillation | [`ShaderMotion`](../reference/motion.md#shadermotion) |
| Fade in | [`Motion / Keyframe`](../reference/motion.md#keyframe) |
| Fade out | [`Motion / Keyframe`](../reference/motion.md#keyframe) |
| Slide and fade | [`Motion / Keyframe`](../reference/motion.md#keyframe) |
| Horizontal shake | [`Motion / Keyframe`](../reference/motion.md#keyframe) |
| Jump and return | [`Motion / Keyframe`](../reference/motion.md#keyframe) |
| Scale pulse around a pivot | [`Motion / Keyframe`](../reference/motion.md#keyframe) |
| Curved entrance | [`Motion / Keyframe`](../reference/motion.md#keyframe) |
| Drift, shrink and fade | [`Motion / Keyframe`](../reference/motion.md#keyframe) |
| Seeded glyph scatter | [`TransitionPreset(exit="scatter_out")`](../reference/motion.md#transitionpreset) |
| Two-stage position and scale tween | [`Motion / Keyframe`](../reference/motion.md#keyframe) |
| Motion along a curve | [`Motion / Keyframe`](../reference/motion.md#keyframe) |
| Sequence fade, jump and release | [`Motion / Keyframe`](../reference/motion.md#keyframe) |
| Pulse opacity with sampled keyframes | [`Motion / Keyframe`](../reference/motion.md#keyframe) |

## Particles

| Card | Setting or type |
| --- | --- |
| Star bursts at timed glyphs | [`Track.particles`](../reference/tracks.md#track) |
| Fluttering petals | [`Track.particles`](../reference/tracks.md#track) |
| Moving section of a curved ribbon | [`VectorPath / ShaderPaint`](../reference/geometry.md#vectorpath) |
| Copies at note onset | [`TextDraw / Motion`](../reference/scenes.md#textdraw) |
| Copies trailing the original motion | [`TextDraw / Motion`](../reference/scenes.md#textdraw) |
| Follow another object's path with delay | [`Motion / Keyframe`](../reference/motion.md#keyframe) |

## Next steps

- [Built-in karaoke effects](../guides/karaoke-effects.md)
- [Example scripts](README.md)
