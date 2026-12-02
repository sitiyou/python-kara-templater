# Component previews and gallery combinations

Component cards show the effects the library provides. Compare individual behaviors on a shared sample when possible. The gallery shows combinations that work together in rendered output. Read `effect_components()` for parameter declarations and script-resolution defaults.

Bound inputs on the solid-color scanline update shader uniforms directly. Other listed controls rebuild the scene. Source examples specify the geometry, timing, code, or renderer their effects require.

## Cue controls

`WipeCue` applies a continuous or stepped color wipe to an icon. `SignalCue` extinguishes icons one at a time. Both accept the same icon names and custom vectors, and `cue_icon()` makes the built-in geometry available separately. `CueMarker.placement` works with both factories. [Text and cues](../guides/text-and-cues.md)

| Independent choice | What it controls |
| --- | --- |
| Icon | Circle, star, petal, or a caller-supplied path. |
| Placement | Inline with lyric spacing, or independent of the lyric. |
| Countdown behavior | Wipe between two colors, or remove icons one at a time. |
| Progress | Advance a color wipe continuously or in steps. |
| Direction | Choose the direction of the wipe or the order of disappearing icons. |

Use the same wipe for a circle, a star, and a petal. To compare icons, hold the animation and placement fixed. To compare wipes and disappearing lamps, hold the icon and timing fixed.

## Gallery review

| Preview | Role |
| --- | --- |
| Scanline and two-color glow | Gallery combination. The scanline locates the moving front, while the halo carries the color transition across sustained notes. |
| Sweep-front sparkles | Gallery combination. The cyan wipe carries the highlight, and sparkles briefly mark the timing frontier. |
| Note pulses and drift | Gallery combination. The pulse marks the onset, the gradient carries the held note, and the drift marks the release. |
| Inline and lamp count-ins, timed ruby | Text and cues examples. They explain placement and shared note boundaries. |
| WGSL ribbon, local-space gradient | Material examples. They show a custom shader and how local paint follows a moving object. |

## Component combinations to unpack

| Area | Existing example | Independent choices |
| --- | --- | --- |
| Lyric highlights | `highlight-zoom-pulse-scanline` selects a single preset that combines pulse and scanline. | Wipe, scanline, glyph pulse, and onset trigger. Front tint and glow can be compared separately. |
| Particles | `entry-petal`, `exit-petal`, and `decoration-petal` bind petals to specific moments. | Particle factory, emission origin, and trigger. `LyricParticles` already exposes the factory and origin separately. |
| Typography and motion | `typography` sets the glyph style, and `LyricRule` arranges motion such as a scale pulse or drift. | Base style, motion, and when it starts. Compare the motion with the same text and timing. |

The [built-in effects guide](../guides/karaoke-effects.md) lists the shipped presets that already bundle these choices.

## Built-in presets

| Category | Card and component IDs |
| --- | --- |
| Entry (20) | `entry-none`, `entry-fade`, `entry-slide-in`, `entry-rise`, `entry-char-fade`, `entry-char-drip`, `entry-spin-flip`, `entry-utopia`, `entry-tilt-pop`, `entry-tracking-in`, `entry-wave-in`, `entry-stretch-in`, `entry-glow-in`, `entry-assemble-in`, `entry-sparkle`, `entry-ripple`, `entry-note`, `entry-petal`, `entry-snow`, `entry-snow-solid` |
| Exit (19) | `exit-none`, `exit-fade`, `exit-slide-out`, `exit-rise`, `exit-char-fade`, `exit-char-drip`, `exit-spin-flip`, `exit-utopia`, `exit-scatter-out`, `exit-converge-out`, `exit-stretch-out`, `exit-glow-out`, `exit-dissolve-out`, `exit-sparkle`, `exit-ripple`, `exit-note`, `exit-petal`, `exit-snow`, `exit-snow-solid` |
| Highlight (7) | `highlight-none`, `highlight-no-wipe`, `highlight-utopia`, `highlight-scanline`, `highlight-utopia-scanline`, `highlight-zoom-pulse`, `highlight-zoom-pulse-scanline` |
| Decoration (8) | `decoration-none`, `decoration-twinkle`, `decoration-twinkle-classic`, `decoration-note`, `decoration-ripple`, `decoration-petal`, `decoration-snow`, `decoration-snow-solid` |

## Individual examples

| Card ID | Component, parameter, or requirement |
| --- | --- |
| `default-recipe` | `entry-fade`, `exit-fade`, `highlight-utopia`, `decoration-none` |
| `duotone` | `lyric-colors.dual_outline` |
| `stroke-flash` | `stroke-flash` |
| `soft-front` | `soft-front` |
| `bars-cue` | `bars-cue` |
| `volume-cue` | `volume-cue` |
| `signal-cue` | `signal-cue` |
| `wipe-cue`, `cue-wipe-stepped` | `wipe-cue.progress` |
| `cue-icon-circle`, `cue-icon-star`, `cue-icon-petal` | `cue_icon()` geometry. Select the shape on `wipe-cue` or `signal-cue`. |
| `text-cue` | `text-cue` |
| `fade-in` | `fade-in` |
| `fade-out` | `fade-out` |
| `slide` | `slide` |
| `jump` | `jump` |
| `scale-pulse` | `scale-pulse` |
| `curve-in` | This clip uses sampled easing along a custom curve. |
| `drift-out` | `drift-out` |
| `scatter-out` | This clip assigns each glyph a sampled departure path. The entry and exit presets include built-in scatter and dissolve. |
| `tween` | `tween-scale.scale` sets the end scale. The example also supplies a destination and a two-stage curve. |
| `move-along` | Requires an authored path and a target for that path. |
| `lyric-highlights` | `lyric-colors` |
| `karaoke-theme` | `lyric-colors` |
| `lyric-gradient` | `lyric-gradient` |
| `linear-gradient` | `lyric-gradient.axis` |
| `glow` | `glow` |
| `secondary-outline` | `outline` |
| `extrusion` | `extrusion` |
| `material-effect` | Requires WGSL and a binding for each visibly editable input. |
| `shader-paint` | Uses authored GLSL and custom arguments. |
| `sparkle` | `sparkle` |
| `petal` | `petal` |
| `ribbon` | Requires the ribbon path and a timed particle factory. |
| `lyric-echo` | `echo` |
| `echoes` | Copies whole objects using an authored object and clock. |
| `ruby` | `ruby-layout` |
| `karaoke-rows` | `karaoke-rows` |
| `vector-guide` | Requires a character-to-vector-path mapping. |
| `rectangle-clip` | The example defines a clip in scene coordinates with explicit keyframes. |
| `trail-path` | Requires an authored path and a trail length. |
| `write-path` | Requires ordered strokes for the drawing. |
| `morph-path` | Requires source and destination paths that can be interpolated. |
| `timeline` | Requires ordered, authored time anchors and animation intervals. |
| `shader-motion` | Requires paired shader code and a Python evaluator. |
| `transform` | The example supplies a transform callback. |
| `state-function` | Requires a state callback and declares which state values it can change. |
| `follow-object` | Requires a specific scene object as the reference target. |
| `object-group` | Requires a scene hierarchy with authored child objects. |
| `rectangle-function` | Uses an authored function for the moving rectangle. |
| `path-function` | Uses an authored function for the changing path. |
| `vector-clip` | This example uses standard ASS vector clipping. |
| `type-family` | `typography.fontname` |
| `type-size` | `typography.fontsize` |
| `type-bold` | `typography.bold` |
| `type-italic` | `typography.italic` |
| `type-spacing` | `typography.spacing` |
| `type-scale` | `typography.scale_x`, `typography.scale_y` |
| `type-border` | `typography.outline` |
| `type-blur` | `glyph-blur.blur` |
| `type-shadow` | `offset-shadow.x`, `offset-shadow.y` |
| `sweep-color` | `highlight-scanline.scanline_color` (supports live binding) |
| `sweep-brighten` | `band-brighten` |
| `sweep-follow-before` | `band-follow-before` |
| `sweep-follow-after` | `band-follow-after` |
| `sweep-width` | `highlight-scanline.scanline_width` (supports live binding) |
| `sweep-softness` | `highlight-scanline.scanline_softness` (supports live binding) |
| `sweep-strength` | `highlight-scanline.scanline_strength` (supports live binding) |
| `sweep-gradient` | `band-gradient` |
| `sweep-feather` | `soft-front.hook_feather` |
| `sweep-front-tint` | `soft-front.front_color` |
| `sweep-angle` | `highlight-scanline.sweep_angle` |
| `sweep-reverse` | `highlight-scanline.reverse_wipe` |
| `sweep-ruby` | `highlight-scanline.ruby_scanline` |
