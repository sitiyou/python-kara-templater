# Karaoke effects

All karaoke effects run directly inside the Rust `portable_scene` compiler on a single pipeline—no dual fast/slow paths.

## Highlights and scanlines

- `SwitchHighlight(color=...)` switches glyph fill color at syllable onset.
- `WipeHighlight(color=..., feather=em(0.18), angle=10.0, reverse=False, pulse="utopia", scanline=Scanline(...))` sweeps smoothly across shaped glyphs and optional ruby readings (`reading_units=True`).
- `Scanline(color=..., width=em(0.16), softness=em(0.08), strength=0.85, reading_only=False)` paints a glowing traveling band across the active wipe front.

## Paint layers and typography

- `Gradient(stops=((0.0, top), (1.0, bottom)), axis="vertical", target="fill")` applies normalized `[0, 1]` ramps on lyric tracks.
- `Glow(color=..., border=5.0, blur=8.0, opacity=0.65)` and `SecondaryOutline(width=3.0, color=...)` layer halos and outer rims behind glyphs.
- `ruby_size`, `ruby_border`, `ruby_bold`, `ruby_italic`, and `ruby_font` customize furigana independently of the main body style.
- `vertical=True` lays out vertical CJK columns; `right_to_left=True` supports RTL scripts.

## Enter/exit transitions and multi-track coordination

- `TransitionPreset(enter="char_fade", exit="fade", enter_duration=0.25, exit_duration=0.25, enter_unit="preset", exit_unit="preset")` attaches built-in presets (`fade`, `rise`, `slide_in`, `slide_out`, `wave_in`, `tracking_in`, `stretch_in`, `stretch_out`, `glow_in`, `glow_out`, `utopia`, `char_fade`, `char_drip`, `tilt_pop`, `spin_flip`, `scatter_out`, `converge_out`).
- Adding multiple `Track` objects to a `Scene(reconcile_tracks=True)` coordinates display handoffs automatically; call `scene.layout()` to inspect exact placed line coordinates and any overlap conflicts.
