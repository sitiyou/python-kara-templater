# API Reference

Public API surface for `kara-templater` (`kara_templater.__all__`).

- [Scenes & Compilation](scenes.md) — `Scene`, `PreparedScene`, `LineRef`, `LyricAnchor`, `LayoutReport`, `LayoutTrack`, `LayoutTransform`, `LayoutHandoff`, `LayoutConflict`, `LayoutLineLocation`, `MeasuredCountIn`, `MeasuredCue`, `MeasuredCuePart`, `MeasuredCueClip`, `MeasuredGlyph`, `Interval`, `SweepTiming`, `Animation`, `GlyphBinding`, `GlyphContext`, `SweepBinding`, `SweepHit`, `MeasuredLine`, `MeasuredSpan`, `MeasuredSyllable`, `TextDraw`, `PathDraw`, `AlphaLevels`, `LinearField`, `BackingLayer`, `CaptionDirection`, `CaptionEffect`, `CaptionStyle`, `FocusSweep`, `InkDevelop`, `OpacityMask`, `Stagger`, `ClusterMotion`, `compose`, `Icon`, `PathMorph`, `StippleMotif`, `StippleVignette`, `Group`, `compile_hook`, `wasm_assets_dir`
- [Tracks & Karaoke Highlights](tracks.md) — `Track`, `TrackRow`, `SoloLine`, `RowContinuity`, `RowFit`, `LyricSpan`, `LyricSymbol`, `LyricWipe`, `ChannelStyle`, `ParticlePreset`, `LyricEffect`, `FragmentClip`, `LyricFragment`, `LyricReplacement`, `WipeHighlight`, `ContourHighlight`, `ScalePulse`, `SwitchHighlight`, `Highlight`, `Scanline`, `StippleDissolve`, `StippleWake`
- [Brushes, Gradients & WGSL Materials](paint.md) — `Brush`, `VariableBlur`, `Gradient`, `DrawGradient`, `Glow`, `SecondaryOutline`, `Extrusion`, `ShaderPaint`, `PaintInput`, `MaterialClip`
- [Motion, Keyframes & Presets](motion.md) — `Motion`, `Keyframe`, `ShaderMotion`, `TransitionPreset`, `PostSweep`, `PhaseMotion`, `Slide`, `four_way_in`, `TransitionKind`, `TransitionUnit`, `sample_keyframes`, `lerp_motion`, `fade_in_out`, `keyframes_from_points`
- [ASS Input & Structured Lyrics](documents.md) — `Document`, `AssStyle`, `AssEvent`, `LyricSource`, `LyricUnit`, `LyricSegment`, `LyricCue`, `CueIcon`, `CuePath`, `CuePlacement`, `CuePreset`, `SignalCue`, `WipeCue`, `StepWipeCue`, `TextCue`, `BarsCue`, `VolumeCue`, `ChapterCue`, `CountInClock`, `SourceFilter`
- [Desktop & Portable Fonts](fonts.md) — `FontSource`, `FontSpec`, `load_font`, `resolve_font`
- [Vector Paths & Geometry](geometry.md) — `VectorPath`, `Contour`, `Vec2`, `Rect`
- [Colors, Expressions & Curves](types.md) — `Color`, `LengthExpr`, `EasingName`, `Curve`, `px`, `em`
