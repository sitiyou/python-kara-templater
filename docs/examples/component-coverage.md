# Component previews and gallery combinations

Preview one component by ID or run a recipe in the same row to see how it works with other layers.

## Compare one component

```sh
python -m examples.component_previews entry-fold build/fold.hook
python -m examples.component_previews oblique-fold build/oblique.hook
```

Substitute a component or recipe ID below. Use the [visual index](README.md) to choose a comparison.

## Entry

| Card and ID | Setting or type | Gallery recipe IDs |
| --- | --- | --- |
| Cut `entry-none` | [`enter="none"`](../reference/motion.md#transitionpreset) | — |
| Line fade-in `entry-fade` | [`enter="fade"`](../reference/motion.md#transitionpreset) | — |
| Rise `entry-rise` | [`enter="rise"`](../reference/motion.md#transitionpreset) | `lollipop` |
| Slide in `entry-slide-in` | [`enter="slide_in"`](../reference/motion.md#transitionpreset) | `coral-italic` |
| Slide in from four directions `entry-four-way-in` | [`enter=four_way_in()`](../reference/motion.md#transitionpreset) | — |
| Rising wave `entry-wave-in` | [`enter="wave_in"`](../reference/motion.md#transitionpreset) | `sakura-breeze` |
| Close letter spacing `entry-tracking-in` | [`enter="tracking_in"`](../reference/motion.md#transitionpreset) | `gold-foil` |
| Stretch in `entry-stretch-in` | [`enter="stretch_in"`](../reference/motion.md#transitionpreset) | `retro-arcade` |
| Glow in `entry-glow-in` | [`enter="glow_in"`](../reference/motion.md#transitionpreset) | `cyber-neon` |
| Radial flare `entry-radial-flare` | [`scene.radial_flare()`](../reference/scenes.md#scene) | — |
| Utopia `entry-utopia` | [`enter="utopia"`](../reference/motion.md#transitionpreset) | — |
| Write `entry-write` | [`enter="write"`](../reference/motion.md#transitionpreset) | `mint-unwrite` |
| Staggered fade-in `entry-char-fade` | [`enter="char_fade"`](../reference/motion.md#transitionpreset) | `winter-frost` |
| Character shear `entry-char-drip` | [`enter="char_drip"`](../reference/motion.md#transitionpreset) | — |
| Tilt and pop `entry-tilt-pop` | [`enter="tilt_pop"`](../reference/motion.md#transitionpreset) | `holo-prism` |
| Spin flip `entry-spin-flip` | [`enter="spin_flip"`](../reference/motion.md#transitionpreset) | — |
| Particle assembly `entry-assemble-in` | [`TransitionPreset(enter='assemble_in')`](../reference/tracks.md#track) | — |
| Starburst `entry-sparkle` | [`TransitionPreset(enter='sparkle')`](../reference/tracks.md#track) | — |
| Ripples `entry-ripple` | [`TransitionPreset(enter='ripple')`](../reference/tracks.md#track) | — |
| Musical notes `entry-note` | [`TransitionPreset(enter='note')`](../reference/tracks.md#track) | — |
| Petals `entry-petal` | [`TransitionPreset(enter='petal')`](../reference/tracks.md#track) | — |
| Open snowflakes `entry-snow` | [`TransitionPreset(enter='snow')`](../reference/tracks.md#track) | — |
| Solid snowflakes `entry-snow-solid` | [`TransitionPreset(enter='snow_solid')`](../reference/tracks.md#track) | — |
| Fold in on a slant `entry-fold` | [`PhaseMotion`](../reference/motion.md#phasemotion) | `oblique-fold` |

## Exit

| Card and ID | Setting or type | Gallery recipe IDs |
| --- | --- | --- |
| Cut `exit-none` | [`exit="none"`](../reference/motion.md#transitionpreset) | — |
| Line fade-out `exit-fade` | [`exit="fade"`](../reference/motion.md#transitionpreset) | `lollipop`, `porcelain-mincho`, `gold-foil`, `frosted-coral` |
| Rise `exit-rise` | [`exit="rise"`](../reference/motion.md#transitionpreset) | — |
| Slide out `exit-slide-out` | [`exit="slide_out"`](../reference/motion.md#transitionpreset) | `coral-italic` |
| Stretch out `exit-stretch-out` | [`exit="stretch_out"`](../reference/motion.md#transitionpreset) | — |
| Glow out `exit-glow-out` | [`exit="glow_out"`](../reference/motion.md#transitionpreset) | `cyber-neon` |
| Utopia (exit after each sung unit) `exit-utopia` | [`exit="utopia"`](../reference/motion.md#transitionpreset) | — |
| Unwrite `exit-unwrite` | [`exit="unwrite"`](../reference/motion.md#transitionpreset) | — |
| Staggered fade-out `exit-char-fade` | [`exit="char_fade"`](../reference/motion.md#transitionpreset) | `sakura-breeze`, `winter-frost` |
| Character shear `exit-char-drip` | [`exit="char_drip"`](../reference/motion.md#transitionpreset) | — |
| Spin flip `exit-spin-flip` | [`exit="spin_flip"`](../reference/motion.md#transitionpreset) | `retro-arcade` |
| Radial scatter `exit-scatter-out` | [`exit="scatter_out"`](../reference/motion.md#transitionpreset) | `holo-prism` |
| Converge `exit-converge-out` | [`exit="converge_out"`](../reference/motion.md#transitionpreset) | — |
| Particle dissolve `exit-dissolve-out` | [`TransitionPreset(exit='dissolve_out')`](../reference/tracks.md#track) | — |
| Starburst `exit-sparkle` | [`TransitionPreset(exit='sparkle')`](../reference/tracks.md#track) | — |
| Ripples `exit-ripple` | [`TransitionPreset(exit='ripple')`](../reference/tracks.md#track) | — |
| Musical notes `exit-note` | [`TransitionPreset(exit='note')`](../reference/tracks.md#track) | — |
| Petals `exit-petal` | [`TransitionPreset(exit='petal')`](../reference/tracks.md#track) | — |
| Open snowflakes `exit-snow` | [`TransitionPreset(exit='snow')`](../reference/tracks.md#track) | — |
| Solid snowflakes `exit-snow-solid` | [`TransitionPreset(exit='snow_solid')`](../reference/tracks.md#track) | — |

## Highlight

| Card and ID | Setting or type | Gallery recipe IDs |
| --- | --- | --- |
| Two voices share one word `independent-wipes` | [`LyricWipe`](../reference/tracks.md#lyricwipe) | — |
| Steady colour wipe `highlight-none` | [`WipeHighlight`](../reference/tracks.md#wipehighlight) | `mint-unwrite`, `sweep-press` |
| Change colour at note onset `highlight-no-wipe` | [`SwitchHighlight`](../reference/tracks.md#switchhighlight) | `retro-arcade`, `lyric-badge` |
| Utopia `highlight-utopia` | [`pulse="utopia"`](../reference/tracks.md#wipehighlight) | — |
| Zoom on held note `highlight-zoom-pulse` | [`pulse="zoom"`](../reference/tracks.md#wipehighlight) | — |
| Two-colour fill and outline `duotone` | [`Track / WipeHighlight`](../reference/tracks.md#wipehighlight) | — |
| Karaoke highlight along glyph outlines `contour-highlight` | [`ContourHighlight`](../reference/tracks.md#contourhighlight) | — |
| Outline flash at note onset `stroke-flash` | [`Track.stroke_flash`](../reference/tracks.md#track) | `cyber-neon`, `retro-arcade` |
| Circumscribe a word `circumscribe` | [`PathDraw / ShaderPaint`](../reference/scenes.md#pathdraw) | — |
| Scanline `highlight-scanline` | [`WipeHighlight / Scanline`](../reference/tracks.md#wipehighlight) | `scanline-and-glow`, `coral-italic`, `cyber-neon`, `gold-foil`, `oblique-fold` |
| Utopia pulse with scanline `highlight-utopia-scanline` | [`WipeHighlight / Scanline`](../reference/tracks.md#wipehighlight) | — |
| Zoom with scanline `highlight-zoom-pulse-scanline` | [`WipeHighlight / Scanline`](../reference/tracks.md#wipehighlight) | — |
| Press a letter at the sweep crossing `sweep-compress` | [`SweepBinding`](../reference/scenes.md#sweepbinding) | `sweep-press` |

## Sweep

| Card and ID | Setting or type | Gallery recipe IDs |
| --- | --- | --- |
| Solid-colour scanline `sweep-color` | [`Scanline.color`](../reference/tracks.md#scanline) | — |
| 32 px scanline `sweep-width` | [`Scanline.width`](../reference/tracks.md#scanline) | — |
| Scanline with an 8 px soft edge `sweep-softness` | [`Scanline.softness`](../reference/tracks.md#scanline) | — |
| Scanline tint strength `sweep-strength` | [`Scanline.strength`](../reference/tracks.md#scanline) | — |
| Feathered wipe edge `sweep-feather` | [`WipeHighlight.feather`](../reference/tracks.md#wipehighlight) | `scanline-and-glow`, `porcelain-mincho`, `winter-frost`, `frosted-coral` |
| Tilted sweep front `sweep-angle` | [`WipeHighlight.angle`](../reference/tracks.md#wipehighlight) | `coral-italic`, `gold-foil`, `oblique-fold` |
| Right-to-left sweep `sweep-reverse` | [`WipeHighlight.reverse`](../reference/tracks.md#wipehighlight) | — |
| Scanline on ruby only `sweep-ruby` | [`Scanline(reading_only=True)`](../reference/tracks.md#scanline) | — |
| Brighten both sides `sweep-brighten` | [`ShaderPaint / MaterialClip`](../reference/paint.md#shaderpaint) | — |
| Follow the waiting colour `sweep-follow-before` | [`ShaderPaint / MaterialClip`](../reference/paint.md#shaderpaint) | — |
| Follow the sung colour `sweep-follow-after` | [`ShaderPaint / MaterialClip`](../reference/paint.md#shaderpaint) | — |
| Gradient scanline `sweep-gradient` | [`ShaderPaint / MaterialClip`](../reference/paint.md#shaderpaint) | — |
| Tinted wipe edge `sweep-front-tint` | [`WipeHighlight.front_color`](../reference/tracks.md#wipehighlight) | `sakura-breeze`, `ink-dust` |
| Stipple wake along the wipe front `stipple-wake` | [`WipeHighlight(color=Color.hex('#f3aa80'), wake=StippleWake(seed=7))`](../reference/tracks.md#stipplewake) | `ink-dust` |

## Post-sweep effects

| Card and ID | Setting or type | Gallery recipe IDs |
| --- | --- | --- |
| Erase on completion `post-unwrite-now` | [`exit='unwrite', exit_timing=PostSweep()`](../reference/motion.md#postsweep) | — |
| Erase one glyph later `post-unwrite` | [`exit='unwrite', exit_timing=PostSweep(lag=1)`](../reference/motion.md#postsweep) | `mint-unwrite` |
| Utopia flip and drop `post-utopia` | [`exit='utopia', exit_timing=PostSweep(lag=1)`](../reference/motion.md#postsweep) | — |
| Fade in place `post-fade` | [`exit='fade', exit_timing=PostSweep(lag=1)`](../reference/motion.md#postsweep) | — |
| Rise and fade `post-rise` | [`exit='rise', exit_timing=PostSweep(lag=1)`](../reference/motion.md#postsweep) | — |
| Spin and flip `post-spin-flip` | [`exit='spin_flip', exit_timing=PostSweep(lag=1)`](../reference/motion.md#postsweep) | — |
| Tilt away `post-char-drip` | [`exit='char_drip', exit_timing=PostSweep(lag=1)`](../reference/motion.md#postsweep) | — |
| Stretch with echoes `post-stretch-out` | [`exit='stretch_out', exit_timing=PostSweep(lag=1)`](../reference/motion.md#postsweep) | — |
| Glow and fade `post-glow-out` | [`exit='glow_out', exit_timing=PostSweep(lag=1)`](../reference/motion.md#postsweep) | — |
| Burst into particles `post-dissolve-out` | [`exit='dissolve_out', exit_timing=PostSweep(lag=1)`](../reference/motion.md#postsweep) | — |
| Release petals `post-petal` | [`exit='petal', exit_timing=PostSweep(lag=1)`](../reference/motion.md#postsweep) | — |
| Sparkle on release `post-sparkle` | [`exit='sparkle', exit_timing=PostSweep(lag=1)`](../reference/motion.md#postsweep) | — |
| Dissolve swept ink into particles `stipple-dissolve` | [`WipeHighlight(color=Color.hex('#f3aa80'), dissolve=StippleDissolve(delay=0.4))`](../reference/tracks.md#stippledissolve) | — |

## Particles and echoes

| Card and ID | Setting or type | Gallery recipe IDs |
| --- | --- | --- |
| Ripples `decoration-ripple` | [`Track(particles=ParticlePreset('ripple'), ...)`](../reference/tracks.md#track) | — |
| Drifting stars `decoration-twinkle` | [`Track(particles=ParticlePreset('twinkle'), ...)`](../reference/tracks.md#track) | `holo-prism` |
| Pulsing stars `decoration-twinkle-classic` | [`Track(particles=ParticlePreset('twinkle_classic'), ...)`](../reference/tracks.md#track) | — |
| Musical notes `decoration-note` | [`Track(particles=ParticlePreset('note'), ...)`](../reference/tracks.md#track) | `retro-arcade` |
| Petals `decoration-petal` | [`Track(particles=ParticlePreset('petal'), ...)`](../reference/tracks.md#track) | `sakura-breeze` |
| Open snowflakes `decoration-snow` | [`Track(particles=ParticlePreset('snow'), ...)`](../reference/tracks.md#track) | `winter-frost` |
| Solid snowflakes `decoration-snow-solid` | [`Track(particles=ParticlePreset('snow_solid'), ...)`](../reference/tracks.md#track) | — |
| Moving section of a curved ribbon `ribbon` | [`VectorPath / ShaderPaint`](../reference/geometry.md#vectorpath) | — |
| Copies at note onset `lyric-echo` | [`TextDraw / Motion`](../reference/scenes.md#textdraw) | — |
| Copies trailing the original motion `echoes` | [`TextDraw / Motion`](../reference/scenes.md#textdraw) | — |
| Follow another object's path with delay `follow-object` | [`Motion / Keyframe`](../reference/motion.md#keyframe) | — |
| Particle silhouette stage `stipple-vignette` | [`StippleVignette / StippleMotif`](../reference/scenes.md#stipplevignette) | — |

## Cues

| Card and ID | Setting or type | Gallery recipe IDs |
| --- | --- | --- |
| Stepped countdown bars `bars-cue` | [`Track.cues`](../reference/documents.md#lyriccue) | — |
| Inline pulsing volume bars `volume-cue` | [`Track.cues`](../reference/documents.md#lyriccue) | — |
| Circular lamps that extinguish in sequence `signal-cue` | [`Track.cues`](../reference/documents.md#lyriccue) | — |
| Count-in placement `cue-placement` | [`LyricCue · Track.cues`](../reference/documents.md#lyriccue) | — |
| Continuous color wipe `wipe-cue` | [`Track.cues`](../reference/documents.md#lyriccue) | — |
| Stepped color wipe `cue-wipe-stepped` | [`Track.cues`](../reference/tracks.md#track) | — |
| Cue icon shapes `cue-icons` | [`Icon('petal', size=60)`](../reference/scenes.md#icon) | — |
| Text countdown `text-cue` | [`Track.cues`](../reference/tracks.md#track) | — |

## Typography

| Card and ID | Setting or type | Gallery recipe IDs |
| --- | --- | --- |
| Serif lettering `type-family` | [`Track.font`](../reference/tracks.md#track) | `porcelain-mincho`, `ink-dust`, `shape-handoff` |
| Font size `type-size` | [`size`](../reference/tracks.md#track) | — |
| Bold lettering `type-bold` | [`bold`](../reference/tracks.md#track) | `sweep-press` |
| Italic lettering `type-italic` | [`italic`](../reference/tracks.md#track) | `coral-italic`, `oblique-fold` |
| Letter spacing `type-spacing` | [`spacing`](../reference/tracks.md#track) | `print-register`, `lyric-badge` |
| Primary outline `type-border` | [`border`](../reference/tracks.md#track) | — |
| Blurred lettering `type-blur` | [`blur`](../reference/tracks.md#track) | — |
| Offset shadow `type-shadow` | [`shadow`](../reference/tracks.md#track) | `lollipop`, `coral-italic`, `retro-arcade`, `print-register`, `oblique-fold` |
| Soft offset shadow `type-soft-shadow` | [`Track.shadow + Track.blur`](../reference/tracks.md#track) | `porcelain-mincho`, `frosted-coral` |
| Horizontal and vertical scale `type-scale` | [`TextDraw.scale`](../reference/scenes.md#textdraw) | — |

## Paint

| Card and ID | Setting or type | Gallery recipe IDs |
| --- | --- | --- |
| Gradient across lyric glyphs `lyric-gradient` | [`Gradient`](../reference/paint.md#gradient) | `gradient-outline-wipe`, `lollipop`, `porcelain-mincho`, `cyber-neon`, `sakura-breeze`, `gold-foil`, `winter-frost`, `frosted-coral` |
| Dry ink `dry-ink` | [`scene.dry_ink()`](../reference/scenes.md#scene) | `print-register` |
| Soft highlight halo `glow` | [`Glow`](../reference/paint.md#glow) | `scanline-and-glow`, `cyber-neon`, `winter-frost`, `frosted-coral` |
| Secondary outline `secondary-outline` | [`SecondaryOutline`](../reference/paint.md#secondaryoutline) | `gradient-outline-wipe`, `lollipop`, `gold-foil`, `retro-arcade` |
| Adjustable colour band `shader-paint` | [`PaintInput`](../reference/paint.md#paintinput) | `holo-prism`, `frosted-coral` |
| Local gradient `linear-gradient` | [`DrawGradient`](../reference/paint.md#drawgradient) | `puzzle-caption` |
| Per-note wipe colours `lyric-highlights` | [`LyricEffect.sung_fill`](../reference/tracks.md#lyriceffect) | — |
| Shared lyric palette `karaoke-theme` | [`Track / WipeHighlight`](../reference/tracks.md#wipehighlight) | — |
| Shaded extrusion `extrusion` | [`Brush(extrusion=…)`](../reference/paint.md#extrusion) | — |
| Animated WGSL material `material-effect` | [`ShaderPaint / MaterialClip`](../reference/paint.md#shaderpaint) | `holo-prism` |
| Moving focus `variable-blur` | [`VariableBlur(((0, -70), (1.5, 70)), max_blur=10, feather=44)`](../reference/paint.md#variableblur) | `puzzle-caption` |

## Layout

| Card and ID | Setting or type | Gallery recipe IDs |
| --- | --- | --- |
| Morph between lyrics in one row `same-row-morph` | [`TransitionPreset(morph=…)`](../reference/motion.md#transitionpreset) | `shape-handoff` |
| Keep matching glyphs between lyrics `matching-shapes` | [`TransitionPreset(morph_matching="shape")`](../reference/motion.md#transitionpreset) | — |
| Morph the remaining glyphs `matching-shapes-morph` | [`TransitionPreset(morph_transform_mismatches=True)`](../reference/motion.md#transitionpreset) | `shape-handoff` |
| Morph lyrics through stipple particles `stipple-morph` | [`TransitionPreset(morph=…, morph_style="stipple")`](../reference/motion.md#transitionpreset) | — |
| Alternating lyric rows `karaoke-rows` | [`Track(source=document, rows=2)`](../reference/tracks.md#track) | — |
| Reflow a line after replacing a word `replacement-reflow` | [`LyricReplacement(LyricSpan.text('line', 'HOSHI'), 'ほし', at='release', layout='reflow', reflow_duration=0.35)`](../reference/tracks.md#lyricreplacement) | — |
| Custom timed lyric symbol `vector-guide` | [`Track.symbols + LyricSymbol`](../reference/tracks.md#track) | — |
| Scale lettering and a vector ring together `object-group` | [`Group(motion=Motion(...), ...)`](../reference/scenes.md#group) | `puzzle-caption` |
| Fit a backplate to the current word `word-backplate` | [`Scene.measure / PathDraw`](../reference/scenes.md#scene) | `lyric-badge` |
| Bilingual puzzle caption `puzzle-caption` | [`puzzle_caption(lines, meter_speed=1)`](../reference/scenes.md#group) | `puzzle-caption` |

## Motion

| Card and ID | Setting or type | Gallery recipe IDs |
| --- | --- | --- |
| Rock around a pivot `pivot-rotation` | [`Keyframe.rotation`](../reference/motion.md#keyframe) | — |
| Vertical oscillation `shader-motion` | [`ShaderMotion`](../reference/motion.md#shadermotion) | — |
| Fade in `fade-in` | [`Motion / Keyframe`](../reference/motion.md#keyframe) | — |
| Fade out `fade-out` | [`Motion / Keyframe`](../reference/motion.md#keyframe) | — |
| Slide and fade `slide` | [`Motion / Keyframe`](../reference/motion.md#keyframe) | — |
| Horizontal shake `shake` | [`Motion / Keyframe`](../reference/motion.md#keyframe) | — |
| Jump and return `jump` | [`Motion / Keyframe`](../reference/motion.md#keyframe) | — |
| Scale pulse around a pivot `scale-pulse` | [`Motion / Keyframe`](../reference/motion.md#keyframe) | — |
| Curved entrance `curve-in` | [`Motion / Keyframe`](../reference/motion.md#keyframe) | — |
| Drift, shrink and fade `drift-out` | [`Motion / Keyframe`](../reference/motion.md#keyframe) | — |
| Two-stage position and scale tween `tween` | [`Motion / Keyframe`](../reference/motion.md#keyframe) | — |
| Motion along a curve `move-along` | [`Motion / Keyframe`](../reference/motion.md#keyframe) | — |
| Sequence fade, jump and release `timeline` | [`Motion / Keyframe`](../reference/motion.md#keyframe) | — |
| Pulse opacity with sampled keyframes `state-function` | [`Motion / Keyframe`](../reference/motion.md#keyframe) | — |

## Geometry

| Card and ID | Setting or type | Gallery recipe IDs |
| --- | --- | --- |
| Fast glyph transition `glyph-transform` | [`PathMorph`](../reference/scenes.md#pathmorph) | — |
| Hold the endpoint `path-draw` | [`PathDraw`](../reference/scenes.md#pathdraw) | `puzzle-caption` |
| Clip and move selected glyph pieces `lyric-fragments` | [`LyricEffect(fragments=…)`](../reference/tracks.md#lyricfragment) | — |
| Animated rectangular reveal `rectangle-clip` | [`ShaderPaint / MaterialClip`](../reference/paint.md#shaderpaint) | — |
| Moving path trail `trail-path` | [`VectorPath / ShaderPaint`](../reference/geometry.md#vectorpath) | — |
| Writing stroke by stroke `write-path` | [`VectorPath / ShaderPaint`](../reference/geometry.md#vectorpath) | — |
| Morph between vector silhouettes `morph-path` | [`PathMorph`](../reference/scenes.md#pathmorph) | — |
| Reveal from the centre with a WGSL mask `rectangle-function` | [`ShaderPaint / MaterialClip`](../reference/paint.md#shaderpaint) | — |
| Shear a triangle by morphing its vertices `path-function` | [`PathMorph`](../reference/scenes.md#pathmorph) | — |
| Reveal through a circular mask `vector-clip` | [`ShaderPaint / MaterialClip`](../reference/paint.md#shaderpaint) | — |
