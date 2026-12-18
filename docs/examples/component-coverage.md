# Component previews and gallery combinations

Preview one component by ID or run a recipe in the same row to see how it works with other layers.

## Compare one component

```sh
python -m examples.component_previews entry-fold build/fold.hook
python -m examples.component_previews oblique-fold build/oblique.hook
```

Substitute a component or recipe ID below. Use the [visual index](README.md) to choose a comparison.

## Entry

| Level | Card and ID | Setting or type | Built from | Gallery recipe IDs |
| --- | --- | --- | --- | --- |
| Primitive | Cut `entry-none` | [`enter="none"`](../reference/motion.md#transitionpreset) | — | — |
| Preset | Line fade-in `entry-fade` | [`enter="fade"`](../reference/motion.md#transitionpreset) | `opacity-keys` | — |
| Preset | Rise `entry-rise` | [`enter="rise"`](../reference/motion.md#transitionpreset) | — | `lollipop` |
| Preset | Slide in `entry-slide-in` | [`enter="slide_in"`](../reference/motion.md#transitionpreset) | `translation`, `opacity-keys` | `coral-italic` |
| Preset | Slide in from four directions `entry-four-way-in` | [`enter=four_way_in()`](../reference/motion.md#transitionpreset) | — | — |
| Preset | Rising wave `entry-wave-in` | [`enter="wave_in"`](../reference/motion.md#transitionpreset) | — | `sakura-breeze` |
| Preset | Close letter spacing `entry-tracking-in` | [`enter="tracking_in"`](../reference/motion.md#transitionpreset) | `type-spacing` | `gold-foil` |
| Preset | Stretch in `entry-stretch-in` | [`enter="stretch_in"`](../reference/motion.md#transitionpreset) | — | `retro-arcade` |
| Preset | Glow in `entry-glow-in` | [`enter="glow_in"`](../reference/motion.md#transitionpreset) | — | `cyber-neon` |
| Preset | Radial flare `entry-radial-flare` | [`scene.radial_flare()`](../reference/scenes.md#scene) | — | — |
| Preset | Utopia `entry-utopia` | [`enter="utopia"`](../reference/motion.md#transitionpreset) | — | — |
| Preset | Write `entry-write` | [`enter="write"`](../reference/motion.md#transitionpreset) | — | `mint-unwrite` |
| Preset | Staggered fade-in `entry-char-fade` | [`enter="char_fade"`](../reference/motion.md#transitionpreset) | `stagger`, `opacity-keys` | `winter-frost` |
| Preset | Character shear `entry-char-drip` | [`enter="char_drip"`](../reference/motion.md#transitionpreset) | — | — |
| Preset | Tilt and pop `entry-tilt-pop` | [`enter="tilt_pop"`](../reference/motion.md#transitionpreset) | — | `holo-prism` |
| Preset | Spin flip `entry-spin-flip` | [`enter="spin_flip"`](../reference/motion.md#transitionpreset) | — | — |
| Preset | Particle assembly `entry-assemble-in` | [`TransitionPreset(enter='assemble_in')`](../reference/tracks.md#track) | — | — |
| Preset | Starburst `entry-sparkle` | [`TransitionPreset(enter='sparkle')`](../reference/tracks.md#track) | — | — |
| Preset | Ripples `entry-ripple` | [`TransitionPreset(enter='ripple')`](../reference/tracks.md#track) | — | — |
| Preset | Musical notes `entry-note` | [`TransitionPreset(enter='note')`](../reference/tracks.md#track) | — | — |
| Preset | Petals `entry-petal` | [`TransitionPreset(enter='petal')`](../reference/tracks.md#track) | — | — |
| Preset | Open snowflakes `entry-snow` | [`TransitionPreset(enter='snow')`](../reference/tracks.md#track) | — | — |
| Preset | Solid snowflakes `entry-snow-solid` | [`TransitionPreset(enter='snow_solid')`](../reference/tracks.md#track) | — | — |
| Example | Fold in on a slant `entry-fold` | [`PhaseMotion`](../reference/motion.md#phasemotion) | — | `oblique-fold` |

## Exit

| Level | Card and ID | Setting or type | Built from | Gallery recipe IDs |
| --- | --- | --- | --- | --- |
| Primitive | Cut `exit-none` | [`exit="none"`](../reference/motion.md#transitionpreset) | — | — |
| Preset | Line fade-out `exit-fade` | [`exit="fade"`](../reference/motion.md#transitionpreset) | `opacity-keys` | `lollipop`, `porcelain-mincho`, `gold-foil`, `frosted-coral` |
| Preset | Rise `exit-rise` | [`exit="rise"`](../reference/motion.md#transitionpreset) | — | — |
| Preset | Slide out `exit-slide-out` | [`exit="slide_out"`](../reference/motion.md#transitionpreset) | `translation`, `opacity-keys` | `coral-italic` |
| Preset | Stretch out `exit-stretch-out` | [`exit="stretch_out"`](../reference/motion.md#transitionpreset) | — | — |
| Preset | Glow out `exit-glow-out` | [`exit="glow_out"`](../reference/motion.md#transitionpreset) | — | `cyber-neon` |
| Preset | Utopia (exit after each sung unit) `exit-utopia` | [`exit="utopia"`](../reference/motion.md#transitionpreset) | — | — |
| Preset | Unwrite `exit-unwrite` | [`exit="unwrite"`](../reference/motion.md#transitionpreset) | — | — |
| Preset | Staggered fade-out `exit-char-fade` | [`exit="char_fade"`](../reference/motion.md#transitionpreset) | `stagger`, `opacity-keys` | `sakura-breeze`, `winter-frost` |
| Preset | Character shear `exit-char-drip` | [`exit="char_drip"`](../reference/motion.md#transitionpreset) | — | — |
| Preset | Spin flip `exit-spin-flip` | [`exit="spin_flip"`](../reference/motion.md#transitionpreset) | — | `retro-arcade` |
| Preset | Radial scatter `exit-scatter-out` | [`exit="scatter_out"`](../reference/motion.md#transitionpreset) | — | `holo-prism` |
| Preset | Converge `exit-converge-out` | [`exit="converge_out"`](../reference/motion.md#transitionpreset) | — | — |
| Preset | Particle dissolve `exit-dissolve-out` | [`TransitionPreset(exit='dissolve_out')`](../reference/tracks.md#track) | — | — |
| Preset | Starburst `exit-sparkle` | [`TransitionPreset(exit='sparkle')`](../reference/tracks.md#track) | — | — |
| Preset | Ripples `exit-ripple` | [`TransitionPreset(exit='ripple')`](../reference/tracks.md#track) | — | — |
| Preset | Musical notes `exit-note` | [`TransitionPreset(exit='note')`](../reference/tracks.md#track) | — | — |
| Preset | Petals `exit-petal` | [`TransitionPreset(exit='petal')`](../reference/tracks.md#track) | — | — |
| Preset | Open snowflakes `exit-snow` | [`TransitionPreset(exit='snow')`](../reference/tracks.md#track) | — | — |
| Preset | Solid snowflakes `exit-snow-solid` | [`TransitionPreset(exit='snow_solid')`](../reference/tracks.md#track) | — | — |

## Highlight

| Level | Card and ID | Setting or type | Built from | Gallery recipe IDs |
| --- | --- | --- | --- | --- |
| Example | Two voices share one word `independent-wipes` | [`LyricWipe`](../reference/tracks.md#lyricwipe) | — | — |
| Primitive | Steady colour wipe `highlight-none` | [`WipeHighlight`](../reference/tracks.md#wipehighlight) | — | `mint-unwrite`, `sweep-press`, `azure-sweep` |
| Primitive | Change colour at note onset `highlight-no-wipe` | [`SwitchHighlight`](../reference/tracks.md#switchhighlight) | — | `retro-arcade`, `lyric-badge` |
| Preset | Utopia `highlight-utopia` | [`pulse="utopia"`](../reference/tracks.md#wipehighlight) | — | — |
| Preset | Zoom on held note `highlight-zoom-pulse` | [`pulse="zoom"`](../reference/tracks.md#wipehighlight) | — | — |
| Example | Two-colour fill and outline `duotone` | [`Track / WipeHighlight`](../reference/tracks.md#wipehighlight) | — | — |
| Primitive | Karaoke highlight along glyph outlines `contour-highlight` | [`ContourHighlight`](../reference/tracks.md#contourhighlight) | — | — |
| Primitive | Outline flash at note onset `stroke-flash` | [`Track.stroke_flash`](../reference/tracks.md#track) | — | `cyber-neon`, `retro-arcade` |
| Example | Circumscribe a word `circumscribe` | [`PathDraw / ShaderPaint`](../reference/scenes.md#pathdraw) | — | — |
| Example | Scanline `highlight-scanline` | [`WipeHighlight / Scanline`](../reference/tracks.md#wipehighlight) | — | `scanline-and-glow`, `coral-italic`, `cyber-neon`, `gold-foil`, `oblique-fold` |
| Example | Utopia pulse with scanline `highlight-utopia-scanline` | [`WipeHighlight / Scanline`](../reference/tracks.md#wipehighlight) | — | — |
| Example | Zoom with scanline `highlight-zoom-pulse-scanline` | [`WipeHighlight / Scanline`](../reference/tracks.md#wipehighlight) | — | — |
| Example | Press a letter at the sweep crossing `sweep-compress` | [`SweepBinding`](../reference/scenes.md#sweepbinding) | — | `sweep-press` |

## Sweep

| Level | Card and ID | Setting or type | Built from | Gallery recipe IDs |
| --- | --- | --- | --- | --- |
| Primitive | Solid-colour scanline `sweep-color` | [`Scanline.color`](../reference/tracks.md#scanline) | — | `azure-sweep` |
| Primitive | 32 px scanline `sweep-width` | [`Scanline.width`](../reference/tracks.md#scanline) | — | — |
| Primitive | Scanline with an 8 px soft edge `sweep-softness` | [`Scanline.softness`](../reference/tracks.md#scanline) | — | — |
| Primitive | Scanline tint strength `sweep-strength` | [`Scanline.strength`](../reference/tracks.md#scanline) | — | — |
| Primitive | Feathered wipe edge `sweep-feather` | [`WipeHighlight.feather`](../reference/tracks.md#wipehighlight) | — | `scanline-and-glow`, `porcelain-mincho`, `winter-frost`, `frosted-coral`, `azure-sweep` |
| Primitive | Tilted sweep front `sweep-angle` | [`WipeHighlight.angle`](../reference/tracks.md#wipehighlight) | — | `coral-italic`, `gold-foil`, `oblique-fold`, `azure-sweep` |
| Primitive | Right-to-left sweep `sweep-reverse` | [`WipeHighlight.reverse`](../reference/tracks.md#wipehighlight) | — | — |
| Primitive | Scanline on ruby only `sweep-ruby` | [`Scanline(reading_only=True)`](../reference/tracks.md#scanline) | — | — |
| Example | Brighten both sides `sweep-brighten` | [`ShaderPaint / MaterialClip`](../reference/paint.md#shaderpaint) | — | — |
| Example | Follow the waiting colour `sweep-follow-before` | [`ShaderPaint / MaterialClip`](../reference/paint.md#shaderpaint) | — | — |
| Example | Follow the sung colour `sweep-follow-after` | [`ShaderPaint / MaterialClip`](../reference/paint.md#shaderpaint) | — | — |
| Example | Gradient scanline `sweep-gradient` | [`ShaderPaint / MaterialClip`](../reference/paint.md#shaderpaint) | — | — |
| Primitive | Tinted wipe edge `sweep-front-tint` | [`WipeHighlight.front_color`](../reference/tracks.md#wipehighlight) | — | `sakura-breeze`, `ink-dust` |
| Preset | Stipple wake along the wipe front `stipple-wake` | [`WipeHighlight(color=Color.hex('#f3aa80'), wake=StippleWake(seed=7))`](../reference/tracks.md#stipplewake) | — | `ink-dust` |

## Post-sweep effects

| Level | Card and ID | Setting or type | Built from | Gallery recipe IDs |
| --- | --- | --- | --- | --- |
| Example | Erase on completion `post-unwrite-now` | [`exit='unwrite', exit_timing=PostSweep()`](../reference/motion.md#postsweep) | — | — |
| Example | Erase one glyph later `post-unwrite` | [`exit='unwrite', exit_timing=PostSweep(lag=1)`](../reference/motion.md#postsweep) | — | `mint-unwrite` |
| Example | Utopia flip and drop `post-utopia` | [`exit='utopia', exit_timing=PostSweep(lag=1)`](../reference/motion.md#postsweep) | — | — |
| Example | Fade in place `post-fade` | [`exit='fade', exit_timing=PostSweep(lag=1)`](../reference/motion.md#postsweep) | — | — |
| Example | Rise and fade `post-rise` | [`exit='rise', exit_timing=PostSweep(lag=1)`](../reference/motion.md#postsweep) | — | — |
| Example | Spin and flip `post-spin-flip` | [`exit='spin_flip', exit_timing=PostSweep(lag=1)`](../reference/motion.md#postsweep) | — | — |
| Example | Tilt away `post-char-drip` | [`exit='char_drip', exit_timing=PostSweep(lag=1)`](../reference/motion.md#postsweep) | — | — |
| Example | Stretch with echoes `post-stretch-out` | [`exit='stretch_out', exit_timing=PostSweep(lag=1)`](../reference/motion.md#postsweep) | — | — |
| Example | Glow and fade `post-glow-out` | [`exit='glow_out', exit_timing=PostSweep(lag=1)`](../reference/motion.md#postsweep) | — | — |
| Example | Burst into particles `post-dissolve-out` | [`exit='dissolve_out', exit_timing=PostSweep(lag=1)`](../reference/motion.md#postsweep) | — | — |
| Example | Release petals `post-petal` | [`exit='petal', exit_timing=PostSweep(lag=1)`](../reference/motion.md#postsweep) | — | — |
| Example | Sparkle on release `post-sparkle` | [`exit='sparkle', exit_timing=PostSweep(lag=1)`](../reference/motion.md#postsweep) | — | — |
| Preset | Dissolve swept ink into particles `stipple-dissolve` | [`WipeHighlight(color=Color.hex('#f3aa80'), dissolve=StippleDissolve(delay=0.4))`](../reference/tracks.md#stippledissolve) | — | — |

## Particles and echoes

| Level | Card and ID | Setting or type | Built from | Gallery recipe IDs |
| --- | --- | --- | --- | --- |
| Preset | Ripples `decoration-ripple` | [`Track(particles=ParticlePreset('ripple'), ...)`](../reference/tracks.md#track) | — | — |
| Preset | Drifting stars `decoration-twinkle` | [`Track(particles=ParticlePreset('twinkle'), ...)`](../reference/tracks.md#track) | — | `holo-prism` |
| Preset | Pulsing stars `decoration-twinkle-classic` | [`Track(particles=ParticlePreset('twinkle_classic'), ...)`](../reference/tracks.md#track) | — | — |
| Preset | Musical notes `decoration-note` | [`Track(particles=ParticlePreset('note'), ...)`](../reference/tracks.md#track) | — | `retro-arcade` |
| Preset | Petals `decoration-petal` | [`Track(particles=ParticlePreset('petal'), ...)`](../reference/tracks.md#track) | — | `sakura-breeze` |
| Preset | Open snowflakes `decoration-snow` | [`Track(particles=ParticlePreset('snow'), ...)`](../reference/tracks.md#track) | — | `winter-frost` |
| Preset | Solid snowflakes `decoration-snow-solid` | [`Track(particles=ParticlePreset('snow_solid'), ...)`](../reference/tracks.md#track) | — | — |
| Example | Moving section of a curved ribbon `ribbon` | [`VectorPath / ShaderPaint`](../reference/geometry.md#vectorpath) | — | — |
| Example | Copies at note onset `lyric-echo` | [`TextDraw / Motion`](../reference/scenes.md#textdraw) | — | — |
| Example | Copies trailing the original motion `echoes` | [`TextDraw / Motion`](../reference/scenes.md#textdraw) | `backing-layer`, `opacity-keys` | — |
| Example | Follow another object's path with delay `follow-object` | [`Motion / Keyframe`](../reference/motion.md#keyframe) | — | — |
| Preset | Particle silhouette stage `stipple-vignette` | [`StippleVignette / StippleMotif`](../reference/scenes.md#stipplevignette) | — | — |

## Cues

| Level | Card and ID | Setting or type | Built from | Gallery recipe IDs |
| --- | --- | --- | --- | --- |
| Preset | Stepped countdown bars `bars-cue` | [`Track.cues`](../reference/documents.md#lyriccue) | — | — |
| Preset | Inline pulsing volume bars `volume-cue` | [`Track.cues`](../reference/documents.md#lyriccue) | — | — |
| Preset | Circular lamps that extinguish in sequence `signal-cue` | [`Track.cues`](../reference/documents.md#lyriccue) | — | — |
| Primitive | Count-in placement `cue-placement` | [`LyricCue · Track.cues`](../reference/documents.md#lyriccue) | — | — |
| Preset | Continuous color wipe `wipe-cue` | [`Track.cues`](../reference/documents.md#lyriccue) | — | — |
| Preset | Stepped color wipe `cue-wipe-stepped` | [`Track.cues`](../reference/tracks.md#track) | — | — |
| Primitive | Cue icon shapes `cue-icons` | [`Icon('petal', size=60)`](../reference/scenes.md#icon) | — | — |
| Preset | Text countdown `text-cue` | [`Track.cues`](../reference/tracks.md#track) | — | — |

## Typography

| Level | Card and ID | Setting or type | Built from | Gallery recipe IDs |
| --- | --- | --- | --- | --- |
| Primitive | Serif lettering `type-family` | [`Track.font`](../reference/tracks.md#track) | — | `porcelain-mincho`, `ink-dust`, `shape-handoff`, `azure-sweep` |
| Primitive | Font size `type-size` | [`size`](../reference/tracks.md#track) | — | — |
| Primitive | Bold lettering `type-bold` | [`bold`](../reference/tracks.md#track) | — | `sweep-press`, `azure-sweep` |
| Primitive | Italic lettering `type-italic` | [`italic`](../reference/tracks.md#track) | — | `coral-italic`, `oblique-fold` |
| Primitive | Letter spacing `type-spacing` | [`spacing`](../reference/tracks.md#track) | — | `print-register`, `lyric-badge`, `azure-sweep` |
| Primitive | Primary outline `type-border` | [`border`](../reference/tracks.md#track) | — | — |
| Primitive | Blurred lettering `type-blur` | [`blur`](../reference/tracks.md#track) | — | — |
| Primitive | Offset shadow `type-shadow` | [`shadow`](../reference/tracks.md#track) | — | `lollipop`, `coral-italic`, `retro-arcade`, `print-register`, `oblique-fold` |
| Example | Soft offset shadow `type-soft-shadow` | [`Track.shadow + Track.blur`](../reference/tracks.md#track) | `type-shadow`, `type-blur` | `porcelain-mincho`, `frosted-coral` |
| Primitive | Horizontal and vertical scale `type-scale` | [`TextDraw.scale`](../reference/scenes.md#textdraw) | — | — |

## Paint

| Level | Card and ID | Setting or type | Built from | Gallery recipe IDs |
| --- | --- | --- | --- | --- |
| Primitive | Gradient across lyric glyphs `lyric-gradient` | [`Gradient`](../reference/paint.md#gradient) | — | `gradient-outline-wipe`, `lollipop`, `porcelain-mincho`, `cyber-neon`, `sakura-breeze`, `gold-foil`, `winter-frost`, `frosted-coral`, `azure-sweep` |
| Preset | Dry ink `dry-ink` | [`scene.dry_ink()`](../reference/scenes.md#scene) | — | `print-register` |
| Primitive | Soft highlight halo `glow` | [`Glow`](../reference/paint.md#glow) | — | `scanline-and-glow`, `cyber-neon`, `winter-frost`, `frosted-coral`, `azure-sweep` |
| Primitive | Secondary outline `secondary-outline` | [`SecondaryOutline`](../reference/paint.md#secondaryoutline) | — | `gradient-outline-wipe`, `lollipop`, `gold-foil`, `retro-arcade` |
| Primitive | Adjustable colour band `shader-paint` | [`PaintInput`](../reference/paint.md#paintinput) | — | `holo-prism`, `frosted-coral` |
| Primitive | Local gradient `linear-gradient` | [`DrawGradient`](../reference/paint.md#drawgradient) | — | — |
| Example | Per-note wipe colours `lyric-highlights` | [`LyricEffect.sung_fill`](../reference/tracks.md#lyriceffect) | — | — |
| Example | Shared lyric palette `karaoke-theme` | [`Track / WipeHighlight`](../reference/tracks.md#wipehighlight) | — | — |
| Primitive | Shaded extrusion `extrusion` | [`Brush(extrusion=…)`](../reference/paint.md#extrusion) | — | — |
| Example | Animated WGSL material `material-effect` | [`ShaderPaint / MaterialClip`](../reference/paint.md#shaderpaint) | — | `holo-prism`, `azure-sweep` |
| Primitive | Moving focus `variable-blur` | [`VariableBlur(((0, -70), (1.5, 70)), max_blur=10, feather=44)`](../reference/paint.md#variableblur) | — | `azure-sweep` |
| Preset | Ink development `ink-develop` | [`InkDevelop()`](../reference/scenes.md#inkdevelop) | `variable-blur`, `alpha-levels` | — |
| Primitive | Linear field `linear-field` | [`LinearField(25)`](../reference/scenes.md#linearfield) | — | — |
| Primitive | Alpha thresholds `alpha-levels` | [`AlphaLevels(0.2, 0.46)`](../reference/scenes.md#alphalevels) | — | — |

## Layout

| Level | Card and ID | Setting or type | Built from | Gallery recipe IDs |
| --- | --- | --- | --- | --- |
| Preset | Morph between lyrics in one row `same-row-morph` | [`TransitionPreset(morph=…)`](../reference/motion.md#transitionpreset) | — | `shape-handoff` |
| Primitive | Keep matching glyphs between lyrics `matching-shapes` | [`TransitionPreset(morph_matching="shape")`](../reference/motion.md#transitionpreset) | — | — |
| Example | Morph the remaining glyphs `matching-shapes-morph` | [`TransitionPreset(morph_transform_mismatches=True)`](../reference/motion.md#transitionpreset) | — | `shape-handoff` |
| Preset | Morph lyrics through stipple particles `stipple-morph` | [`TransitionPreset(morph=…, morph_style="stipple")`](../reference/motion.md#transitionpreset) | — | — |
| Primitive | Alternating lyric rows `karaoke-rows` | [`Track(source=document, rows=2)`](../reference/tracks.md#track) | — | — |
| Primitive | Reflow a line after replacing a word `replacement-reflow` | [`LyricReplacement(LyricSpan.text('line', 'HOSHI'), 'ほし', at='release', layout='reflow', reflow_duration=0.35)`](../reference/tracks.md#lyricreplacement) | — | — |
| Primitive | Custom timed lyric symbol `vector-guide` | [`Track.symbols + LyricSymbol`](../reference/tracks.md#track) | — | — |
| Primitive | Scale lettering and a vector ring together `object-group` | [`Group(motion=Motion(...), ...)`](../reference/scenes.md#group) | — | — |
| Example | Fit a backplate to the current word `word-backplate` | [`Scene.measure / PathDraw`](../reference/scenes.md#scene) | — | `lyric-badge` |
| Primitive | Backing copy `backing-layer` | [`BackingLayer(brush, offset=…)`](../reference/scenes.md#backinglayer) | — | — |

## Motion

| Level | Card and ID | Setting or type | Built from | Gallery recipe IDs |
| --- | --- | --- | --- | --- |
| Primitive | Opacity keys `opacity-keys` | [`Keyframe(opacity=…)`](../reference/motion.md#keyframe) | — | — |
| Primitive | Translation `translation` | [`Keyframe(x=…, y=…)`](../reference/motion.md#keyframe) | — | `azure-sweep` |
| Primitive | Shear `shear` | [`Keyframe(skew_x=…)`](../reference/motion.md#keyframe) | — | `azure-sweep` |
| Primitive | Stagger `stagger` | [`Stagger(0.19).offsets(6)`](../reference/scenes.md#stagger) | — | `azure-sweep` |
| Primitive | Rotation about a pivot `pivot-rotation` | [`Keyframe.rotation`](../reference/motion.md#keyframe) | — | — |
| Primitive | Vertical oscillation `shader-motion` | [`ShaderMotion`](../reference/motion.md#shadermotion) | — | — |
| Example | Fade in `fade-in` | [`Motion / Keyframe`](../reference/motion.md#keyframe) | `opacity-keys` | — |
| Example | Fade out `fade-out` | [`Motion / Keyframe`](../reference/motion.md#keyframe) | `opacity-keys` | — |
| Example | Word bounce and reverse exit `word-bounce` | [`TextDraw / Motion / Keyframe`](../reference/motion.md#keyframe) | `stagger`, `translation`, `opacity-keys`, `type-blur` | — |
| Example | Slide and fade `slide` | [`Motion / Keyframe`](../reference/motion.md#keyframe) | `translation`, `opacity-keys` | — |
| Example | Horizontal shake `shake` | [`Motion / Keyframe`](../reference/motion.md#keyframe) | `translation` | — |
| Example | Jump and return `jump` | [`Motion / Keyframe`](../reference/motion.md#keyframe) | `translation` | — |
| Example | Scale pulse around a pivot `scale-pulse` | [`Motion / Keyframe`](../reference/motion.md#keyframe) | — | — |
| Example | Curved entrance `curve-in` | [`Motion / Keyframe`](../reference/motion.md#keyframe) | — | — |
| Example | Drift, shrink and fade `drift-out` | [`Motion / Keyframe`](../reference/motion.md#keyframe) | `translation`, `opacity-keys` | — |
| Example | Two-stage position and scale tween `tween` | [`Motion / Keyframe`](../reference/motion.md#keyframe) | — | — |
| Example | Motion along a curve `move-along` | [`Motion / Keyframe`](../reference/motion.md#keyframe) | — | — |
| Example | Sequence fade, jump and release `timeline` | [`Motion / Keyframe`](../reference/motion.md#keyframe) | `translation`, `opacity-keys` | — |
| Example | Pulse opacity with sampled keyframes `state-function` | [`Motion / Keyframe`](../reference/motion.md#keyframe) | — | — |

## Geometry

| Level | Card and ID | Setting or type | Built from | Gallery recipe IDs |
| --- | --- | --- | --- | --- |
| Example | Fast glyph transition `glyph-transform` | [`PathMorph`](../reference/scenes.md#pathmorph) | — | — |
| Primitive | Hold the endpoint `path-draw` | [`PathDraw`](../reference/scenes.md#pathdraw) | — | — |
| Example | Clip and move selected glyph pieces `lyric-fragments` | [`LyricEffect(fragments=…)`](../reference/tracks.md#lyricfragment) | — | — |
| Example | Animated rectangular reveal `rectangle-clip` | [`ShaderPaint / MaterialClip`](../reference/paint.md#shaderpaint) | — | — |
| Example | Moving path trail `trail-path` | [`VectorPath / ShaderPaint`](../reference/geometry.md#vectorpath) | — | — |
| Example | Writing stroke by stroke `write-path` | [`VectorPath / ShaderPaint`](../reference/geometry.md#vectorpath) | — | — |
| Primitive | Morph between vector silhouettes `morph-path` | [`PathMorph`](../reference/scenes.md#pathmorph) | — | — |
| Example | Reveal from the centre with a WGSL mask `rectangle-function` | [`ShaderPaint / MaterialClip`](../reference/paint.md#shaderpaint) | — | — |
| Example | Shear a triangle by morphing its vertices `path-function` | [`PathMorph`](../reference/scenes.md#pathmorph) | — | — |
| Example | Reveal through a circular mask `vector-clip` | [`ShaderPaint / MaterialClip`](../reference/paint.md#shaderpaint) | — | — |
| Primitive | Opacity mask `opacity-mask` | [`OpacityMask(feather=42)`](../reference/scenes.md#opacitymask) | — | — |
