# API Reference

Public API surface for `kara-templater` (`kara_templater.__all__`).

- [Scenes & Compilation](scenes.md) — `Scene`, `PreparedScene`, `LyricAnchor`, `MeasuredGlyph`, `MeasuredSpan`, `TextDraw`, `PathDraw`, `Transform`, `Group`, `compile_hook`, `layout_tracks`, `wasm_assets_dir`
- [Tracks & Karaoke Highlights](tracks.md) — `Track`, `LyricSpan`, `LyricEffect`, `FragmentClip`, `LyricFragment`, `LyricReplacement`, `WipeHighlight`, `SwitchHighlight`, `Highlight`, `Scanline`
- [Brushes, Gradients & WGSL Materials](paint.md) — `Brush`, `Gradient`, `DrawGradient`, `Glow`, `SecondaryOutline`, `Extrusion`, `ShaderPaint`, `PaintInput`, `MaterialClip`
- [Motion, Keyframes & Presets](motion.md) — `Motion`, `Keyframe`, `ShaderMotion`, `TransitionPreset`, `PhaseMotion`, `Slide`, `four_way_in`, `TransitionKind`, `TransitionUnit`, `sample_keyframes`, `lerp_motion`, `fade_in_out`, `keyframes_from_points`
- [ASS Input & Structured Lyrics](documents.md) — `Document`, `AssStyle`, `AssEvent`, `LyricSource`, `LyricUnit`, `LyricSegment`, `LyricCue`, `SourceFilter`
- [Desktop & Portable Fonts](fonts.md) — `FontSource`, `FontSpec`, `load_font`, `resolve_font`
- [Vector Paths & Geometry](geometry.md) — `VectorPath`, `Contour`, `Vec2`, `Rect`
- [Colors, Expressions & Curves](types.md) — `Color`, `LengthExpr`, `TimeExpr`, `EasingName`, `Curve`, `px`, `em`, `seconds`, `beats`
