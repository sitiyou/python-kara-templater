# Component previews and gallery combinations

Open a component preview to see a specific effect. Use the gallery's runnable combinations as starting points for karaoke templates. The tables below list all 12 categories and their Python entry points.

## Compare one component

```sh
python -m examples.component_previews entry-wave-in build/wave.hook
```

The [component catalogue](components.toml) lists the IDs for the cards below. The same command also accepts [gallery recipe IDs](gallery.toml), such as `ink-dust`.

## Entry

| Card | Setting or type |
| --- | --- |
| Cut | [`enter="none"`](../reference/motion.md#transitionpreset) |
| Line fade-in | [`enter="fade"`](../reference/motion.md#transitionpreset) |
| Rise | [`enter="rise"`](../reference/motion.md#transitionpreset) |
| Slide in | [`enter="slide_in"`](../reference/motion.md#transitionpreset) |
| Slide in from four directions | [`enter=four_way_in()`](../reference/motion.md#transitionpreset) |
| Rising wave | [`enter="wave_in"`](../reference/motion.md#transitionpreset) |
| Close letter spacing | [`enter="tracking_in"`](../reference/motion.md#transitionpreset) |
| Stretch in | [`enter="stretch_in"`](../reference/motion.md#transitionpreset) |
| Glow in | [`enter="glow_in"`](../reference/motion.md#transitionpreset) |
| Radial flare | [`scene.radial_flare()`](../reference/scenes.md#scene) |
| Write | [`enter="write"`](../reference/motion.md#transitionpreset) |
| Utopia | [`enter="utopia"`](../reference/motion.md#transitionpreset) |
| Staggered fade-in | [`enter="char_fade"`](../reference/motion.md#transitionpreset) |
| Character shear | [`enter="char_drip"`](../reference/motion.md#transitionpreset) |
| Tilt and pop | [`enter="tilt_pop"`](../reference/motion.md#transitionpreset) |
| Spin flip | [`enter="spin_flip"`](../reference/motion.md#transitionpreset) |
| Particle assembly | [`TransitionPreset(enter='assemble_in')`](../reference/tracks.md#track) |
| Starburst | [`TransitionPreset(enter='sparkle')`](../reference/tracks.md#track) |
| Ripples | [`TransitionPreset(enter='ripple')`](../reference/tracks.md#track) |
| Musical notes | [`TransitionPreset(enter='note')`](../reference/tracks.md#track) |
| Petals | [`TransitionPreset(enter='petal')`](../reference/tracks.md#track) |
| Open snowflakes | [`TransitionPreset(enter='snow')`](../reference/tracks.md#track) |
| Solid snowflakes | [`TransitionPreset(enter='snow_solid')`](../reference/tracks.md#track) |

## Exit

| Card | Setting or type |
| --- | --- |
| Cut | [`exit="none"`](../reference/motion.md#transitionpreset) |
| Line fade-out | [`exit="fade"`](../reference/motion.md#transitionpreset) |
| Rise | [`exit="rise"`](../reference/motion.md#transitionpreset) |
| Slide out | [`exit="slide_out"`](../reference/motion.md#transitionpreset) |
| Stretch out | [`exit="stretch_out"`](../reference/motion.md#transitionpreset) |
| Glow out | [`exit="glow_out"`](../reference/motion.md#transitionpreset) |
| Unwrite | [`exit="unwrite"`](../reference/motion.md#transitionpreset) |
| Utopia (exit after each sung unit) | [`exit="utopia"`](../reference/motion.md#transitionpreset) |
| Staggered fade-out | [`exit="char_fade"`](../reference/motion.md#transitionpreset) |
| Character shear | [`exit="char_drip"`](../reference/motion.md#transitionpreset) |
| Spin flip | [`exit="spin_flip"`](../reference/motion.md#transitionpreset) |
| Radial scatter | [`exit="scatter_out"`](../reference/motion.md#transitionpreset) |
| Converge | [`exit="converge_out"`](../reference/motion.md#transitionpreset) |
| Particle dissolve | [`TransitionPreset(exit='dissolve_out')`](../reference/tracks.md#track) |
| Starburst | [`TransitionPreset(exit='sparkle')`](../reference/tracks.md#track) |
| Ripples | [`TransitionPreset(exit='ripple')`](../reference/tracks.md#track) |
| Musical notes | [`TransitionPreset(exit='note')`](../reference/tracks.md#track) |
| Petals | [`TransitionPreset(exit='petal')`](../reference/tracks.md#track) |
| Open snowflakes | [`TransitionPreset(exit='snow')`](../reference/tracks.md#track) |
| Solid snowflakes | [`TransitionPreset(exit='snow_solid')`](../reference/tracks.md#track) |

## Highlight

| Card | Setting or type |
| --- | --- |
| Two voices share one word | [`LyricWipe`](../reference/tracks.md#lyricwipe) |
| Steady colour wipe | [`WipeHighlight`](../reference/tracks.md#wipehighlight) |
| Change colour at note onset | [`SwitchHighlight`](../reference/tracks.md#switchhighlight) |
| Utopia | [`pulse="utopia"`](../reference/tracks.md#wipehighlight) |
| Zoom on held note | [`pulse="zoom"`](../reference/tracks.md#wipehighlight) |
| Two-colour fill and outline | [`Track / WipeHighlight`](../reference/tracks.md#wipehighlight) |
| Karaoke highlight along glyph outlines | [`ContourHighlight`](../reference/tracks.md#contourhighlight) |
| Outline flash at note onset | [`Track.stroke_flash`](../reference/tracks.md#track) |
| Circumscribe a word | [`PathDraw`](../reference/scenes.md#pathdraw) / [`ShaderPaint`](../reference/paint.md#shaderpaint) |
| Scanline | [`WipeHighlight / Scanline`](../reference/tracks.md#wipehighlight) |
| Utopia pulse with scanline | [`WipeHighlight / Scanline`](../reference/tracks.md#wipehighlight) |
| Zoom with scanline | [`WipeHighlight / Scanline`](../reference/tracks.md#wipehighlight) |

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
| Stipple wake along the wipe front | [`WipeHighlight(color=Color.hex('#f3aa80'), wake=StippleWake(seed=7))`](../reference/tracks.md#stipplewake) |

## Post-sweep effects

| Card | Setting or type |
| --- | --- |
| Erase on completion | [`exit="unwrite", exit_timing=PostSweep()`](../reference/motion.md#postsweep) |
| Erase one glyph later | [`exit="unwrite", exit_timing=PostSweep(lag=1)`](../reference/motion.md#postsweep) |
| Utopia flip and drop | [`exit="utopia", exit_timing=PostSweep(lag=1)`](../reference/motion.md#postsweep) |
| Fade in place | [`exit="fade", exit_timing=PostSweep(lag=1)`](../reference/motion.md#postsweep) |
| Rise and fade | [`exit="rise", exit_timing=PostSweep(lag=1)`](../reference/motion.md#postsweep) |
| Spin and flip | [`exit="spin_flip", exit_timing=PostSweep(lag=1)`](../reference/motion.md#postsweep) |
| Tilt away | [`exit="char_drip", exit_timing=PostSweep(lag=1)`](../reference/motion.md#postsweep) |
| Stretch with echoes | [`exit="stretch_out", exit_timing=PostSweep(lag=1)`](../reference/motion.md#postsweep) |
| Glow and fade | [`exit="glow_out", exit_timing=PostSweep(lag=1)`](../reference/motion.md#postsweep) |
| Burst into particles | [`exit="dissolve_out", exit_timing=PostSweep(lag=1)`](../reference/motion.md#postsweep) |
| Release petals | [`exit="petal", exit_timing=PostSweep(lag=1)`](../reference/motion.md#postsweep) |
| Sparkle on release | [`exit="sparkle", exit_timing=PostSweep(lag=1)`](../reference/motion.md#postsweep) |
| Dissolve swept ink into particles | [`WipeHighlight(color=Color.hex('#f3aa80'), dissolve=StippleDissolve(delay=0.4))`](../reference/tracks.md#stippledissolve) |

## Particles and echoes

| Card | Setting or type |
| --- | --- |
| Ripples | [`Track(particles=ParticlePreset('ripple'), ...)`](../reference/tracks.md#track) |
| Drifting stars | [`Track(particles=ParticlePreset('twinkle'), ...)`](../reference/tracks.md#track) |
| Pulsing stars | [`Track(particles=ParticlePreset('twinkle_classic'), ...)`](../reference/tracks.md#track) |
| Musical notes | [`Track(particles=ParticlePreset('note'), ...)`](../reference/tracks.md#track) |
| Petals | [`Track(particles=ParticlePreset('petal'), ...)`](../reference/tracks.md#track) |
| Open snowflakes | [`Track(particles=ParticlePreset('snow'), ...)`](../reference/tracks.md#track) |
| Solid snowflakes | [`Track(particles=ParticlePreset('snow_solid'), ...)`](../reference/tracks.md#track) |
| Moving section of a curved ribbon | [`VectorPath / ShaderPaint`](../reference/geometry.md#vectorpath) |
| Copies at note onset | [`TextDraw / Motion`](../reference/scenes.md#textdraw) |
| Copies trailing the original motion | [`TextDraw / Motion`](../reference/scenes.md#textdraw) |
| Follow another object's path with delay | [`Motion / Keyframe`](../reference/motion.md#keyframe) |
| Particle silhouette stage | [`StippleVignette`](../reference/scenes.md#stipplevignette) / [`StippleMotif`](../reference/scenes.md#stipplemotif) |

## Cues

| Card | Setting or type |
| --- | --- |
| Stepped countdown bars | [`Track.cues`](../reference/documents.md#lyriccue) |
| Inline pulsing volume bars | [`Track.cues`](../reference/documents.md#lyriccue) |
| Circular lamps that extinguish in sequence | [`Track.cues`](../reference/documents.md#lyriccue) |
| Count-in placement | [`LyricCue · Track.cues`](../reference/documents.md#lyriccue) |
| Continuous color wipe | [`Track.cues`](../reference/documents.md#lyriccue) |
| Stepped color wipe | [`Track.cues`](../reference/tracks.md#track) |
| Cue icon shapes | [`Icon('star', size=82)`](../reference/scenes.md#icon) |
| Text countdown | [`Track.cues`](../reference/tracks.md#track) |

## Typography

| Card | Setting or type |
| --- | --- |
| Serif lettering | [`Track.font`](../reference/tracks.md#track) |
| Font size | [`size`](../reference/tracks.md#track) |
| Bold lettering | [`bold`](../reference/tracks.md#track) |
| Italic lettering | [`italic`](../reference/tracks.md#track) |
| Letter spacing | [`spacing`](../reference/tracks.md#track) |
| Primary outline | [`border`](../reference/tracks.md#track) |
| Blurred lettering | [`blur`](../reference/tracks.md#track) |
| Offset shadow | [`shadow`](../reference/tracks.md#track) |
| Soft offset shadow | [`Track.shadow + Track.blur`](../reference/tracks.md#track) |
| Horizontal and vertical scale | [`TextDraw.scale`](../reference/scenes.md#textdraw) |

## Paint

| Card | Setting or type |
| --- | --- |
| Gradient across lyric glyphs | [`Gradient`](../reference/paint.md#gradient) |
| Dry ink | [`scene.dry_ink()`](../reference/scenes.md#scene) |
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
| Morph between lyrics in one row | [`TransitionPreset(morph=…)`](../reference/motion.md#transitionpreset) |
| Keep matching glyphs between lyrics | [`TransitionPreset(morph_matching="shape")`](../reference/motion.md#transitionpreset) |
| Morph the remaining glyphs | [`TransitionPreset(morph_transform_mismatches=True)`](../reference/motion.md#transitionpreset) |
| Morph lyrics through stipple particles | [`TransitionPreset(morph=…, morph_style="stipple")`](../reference/motion.md#transitionpreset) |
| Alternating lyric rows | [`Track(source=document, rows=2)`](../reference/tracks.md#track) |
| Reflow a line after replacing a word | [`LyricReplacement(LyricSpan.text('line', 'HOSHI'), 'ほし', at='release', layout='reflow', reflow_duration=0.35)`](../reference/tracks.md#lyricreplacement) |
| Custom timed lyric symbol | [`Track.symbols + LyricSymbol`](../reference/tracks.md#track) |
| Scale lettering and a vector ring together | [`Group(motion=Motion(...), ...)`](../reference/scenes.md#group) |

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
| Two-stage position and scale tween | [`Motion / Keyframe`](../reference/motion.md#keyframe) |
| Motion along a curve | [`Motion / Keyframe`](../reference/motion.md#keyframe) |
| Sequence fade, jump and release | [`Motion / Keyframe`](../reference/motion.md#keyframe) |
| Pulse opacity with sampled keyframes | [`Motion / Keyframe`](../reference/motion.md#keyframe) |

## Geometry

| Card | Setting or type |
| --- | --- |
| Fast glyph transition | [`PathMorph`](../reference/scenes.md#pathmorph) |
| Hold the endpoint | [`PathDraw`](../reference/scenes.md#pathdraw) |
| Clip and move selected glyph pieces | [`LyricEffect(fragments=…)`](../reference/tracks.md#lyricfragment) |
| Animated rectangular reveal | [`ShaderPaint / MaterialClip`](../reference/paint.md#shaderpaint) |
| Moving path trail | [`VectorPath / ShaderPaint`](../reference/geometry.md#vectorpath) |
| Writing stroke by stroke | [`VectorPath / ShaderPaint`](../reference/geometry.md#vectorpath) |
| Morph between vector silhouettes | [`PathMorph`](../reference/scenes.md#pathmorph) |
| Reveal from the centre with a WGSL mask | [`ShaderPaint / MaterialClip`](../reference/paint.md#shaderpaint) |
| Shear a triangle by morphing its vertices | [`PathMorph`](../reference/scenes.md#pathmorph) |
| Reveal through a circular mask | [`ShaderPaint / MaterialClip`](../reference/paint.md#shaderpaint) |
