# Karaoke effects

## Highlight and paint

`SwitchHighlight` changes the fill at syllable onset. `WipeHighlight`
sweeps across the shaped text. Set `reading_units=True` to time the body
sweep to the ruby segments, or attach a `Scanline` to draw a band at the
active front. Use `feather` for a soft color boundary and `pulse` for an
onset animation. See the [highlight parameters](../reference/tracks.md).

A track `Gradient` places its stops along a normalized 0–1 axis. `Glow` and
`SecondaryOutline` add a soft halo and a second outline. Use the track's
`after_*` settings for paint that changes with the sung state. See the
[basic wipe example](../../examples/basic_wipe.py) and [paint reference](../reference/paint.md).

## Layout and transitions

Use `ruby_font`, `ruby_size`, `ruby_border`, `ruby_bold`, and `ruby_italic`
to style readings independently. Set `vertical=True` for vertical lyrics
or `right_to_left=True` for right-to-left layout.

Attach `TransitionPreset` to a track to animate entering and exiting lines.
For example, `TransitionPreset(enter="char_fade")` staggers the entrance by
character while inheriting the default exit. See the
[transition reference](../reference/motion.md) for available presets.

For multiple voices, add one `Track` per voice and use `SourceFilter`
to select events by style, actor, effect, or chapter. Give each track a
`region` to place it separately. Track handoff coordination is enabled
by default for Hook compilation. Inspect `scene.layout()["conflicts"]`
for overlaps that cannot be reconciled by adjusting display windows.
See the [two-track example](../../examples/bilingual_tracks.py).
