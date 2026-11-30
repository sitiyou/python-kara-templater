"""Relative recipe parameters bind to the same targets in every delivery path."""

from dataclasses import replace

import pytest

from kara_templater import (
    BLUE,
    RED,
    Color,
    CueMarker,
    CuePreset,
    Document,
    FadeIn,
    Glyph,
    KaraokeEffects,
    KaraokeTheme,
    Layout,
    Line,
    LyricRule,
    Note,
    ScalePulse,
    SceneCompileError,
    Style,
    TextCue,
    TextObject,
    Track,
    build_lyric_scene,
)
from kara_templater.karaoke_effects import _walk
from kara_templater.lyrics.highlights import _FeatheredWipeClip


@pytest.mark.parametrize(("ruby_size", "fixed"), [(36, False), (48, False), (48, True)])
def test_body_and_reading_share_resolved_export_widths(tmp_path, ruby_size, fixed):
    body = Style(fontname="DejaVu Sans", fontsize=72)
    doc = Document.create(
        styles=(body, replace(body, name="Default-furigana", fontsize=ruby_size))
    )
    doc.records.append(Line(text=r"{\k100}A|x", end_time=1000))
    effect = KaraokeEffects.duotone(feather=12) if fixed else KaraokeEffects.duotone()
    scene = build_lyric_scene(
        doc, tracks=(Track(id="main", layout=Layout(), effects=(effect,)),)
    )
    (line,) = scene.lines
    expected = {"A": 12, "x": 12 if fixed else ruby_size / 6}

    def clips(node):
        if isinstance(node.clip, _FeatheredWipeClip):
            yield node.text, node.clip.width
        for child in getattr(node, "children", ()):
            yield from clips(child)

    assert dict(clips(line)) == expected
    with pytest.raises(SceneCompileError, match="feathered wipes"):
        scene.ass.compile()
    scene.export(tmp_path / "song.hook", fps=20)
    assert "//!HOOK MAIN" in (tmp_path / "song.hook").read_text()


@pytest.mark.parametrize(
    ("italic", "angle", "slanted"), [(False, None, False), (True, None, True), (True, 0, False)]
)
def test_default_sweep_follows_font_style_with_an_explicit_override(italic, angle, slanted):
    doc = Document.create(styles=(Style(fontname="DejaVu Sans", italic=italic),))
    doc.records.append(Line(text=r"{\k100}A", end_time=1000))
    effect = KaraokeEffects(entry="none", exit="none", highlight="none", sweep_angle=angle)
    scene = build_lyric_scene(doc, tracks=(Track(id="main", effects=(effect,)),))

    if slanted:
        with pytest.raises(SceneCompileError, match="use sweep_angle=0"):
            scene.ass.compile()
    else:
        assert scene.ass.compile().event_count > 0


def test_interval_expressions_and_factory_read_the_same_source_note():
    doc = Document.create(styles=(Style(fontsize=72),))
    doc.records.append(Line(text=r"{\k20}A{\k100}#{\k0}B", end_time=1200))
    clocks = []

    def pulse(ctx):
        clocks.append(
            (ctx.resolve(Note.duration), ctx.duration, ctx.resolve(Glyph.font_size / 6))
        )
        return ScalePulse(peak=1.15)

    scene = build_lyric_scene(
        doc,
        tracks=(
            Track(
                id="main",
                effects=(
                    LyricRule(
                        "character", "timing", pulse, duration=Note.duration / 2
                    ),
                    LyricRule(
                        "character",
                        "after_timing",
                        FadeIn(),
                        duration=0.1,
                        offset=(Note.duration / 4).clamp(0.06, 0.20),
                    ),
                ),
            ),
        ),
    )
    assert clocks == [(0.2, 0.1, 12), (1, 0.5, 12), (0, 0, 12)]
    identity = scene.lines[0].query("character")[0].id
    evaluator = scene.evaluator()
    assert evaluator.at(identity, 0.45).scale.x == pytest.approx(1.15)
    assert evaluator.at(identity, 0.05).scale.x == pytest.approx(1.15)
    assert evaluator.at(identity, 1.45).opacity == pytest.approx(0.5)
    assert len(clocks) == 3
    with pytest.raises(ValueError, match=r"LyricRule.duration requires Note.duration"):
        build_lyric_scene(
            doc,
            tracks=(
                Track(
                    id="bad",
                    effects=(
                        LyricRule("line", "enter", FadeIn(), duration=Note.duration),
                    ),
                ),
            ),
        )


def test_theme_inheritance_reaches_cues_and_respects_effect_ink():
    doc = Document.create()
    marker = CueMarker("lead", "count").markup()
    doc.records.append(
        Line(text=marker + r"{\1c&H00FF00&\k100}A", start_time=2000, end_time=3000)
    )
    seen = []

    def cue(ctx):
        seen.append((ctx.colors.before.fill, ctx.colors.after.fill))
        return TextCue()(ctx)

    palette = KaraokeTheme(after_fill=RED, before_fill=BLUE)
    ink = KaraokeEffects.duotone()
    harmony = Color(40, 200, 188)
    tracks = tuple(
        Track(
            id=name,
            theme=theme,
            effects=(effect,),
            cues={"count": CuePreset(factory=cue)},
        )
        for name, theme, effect in (
            ("main", KaraokeTheme(), ink),
            ("harmony", KaraokeTheme(after_fill=harmony), ink),
            ("accent", KaraokeTheme(after_fill=harmony), replace(ink, after_fill=BLUE)),
        )
    )
    scene = build_lyric_scene(doc, tracks=tracks, theme=palette)
    assert seen == [(BLUE, RED), (BLUE, harmony), (BLUE, BLUE)]
    assert [next(node.state.fill for node in _walk(line) if isinstance(node, TextObject) and isinstance(node.clip, _FeatheredWipeClip)) for line in scene.lines] == [RED, harmony, BLUE]
    assert ink.after_fill is None
    assert ink.with_theme(palette).particle_color == "follow_after"
    assert (
        ink.with_theme(palette).shine
        != ink.with_theme(KaraokeTheme(after_fill=harmony)).shine
    )


def test_canvas_and_animation_fields_resolve_at_their_own_stage():
    from kara_templater import Animation, Canvas

    doc = Document.create(width=640, height=360)
    doc.records.append(Line(text=r"{\k100}A", start_time=1000, end_time=2000))
    recipe = KaraokeEffects(
        highlight="scanline",
        scanline_width=Canvas.height / 45,
        scanline_softness=Glyph.font_size / 8,
    )
    calls = []

    def pulse(ctx):
        calls.append(
            (
                ctx.resolve(Canvas.height),
                ctx.resolve(Animation.duration),
                ctx.resolve(Note.duration),
            )
        )
        return ScalePulse()

    scene = build_lyric_scene(
        doc,
        tracks=(
            Track(
                id="main",
                effects=(
                    recipe,
                    LyricRule(
                        "character",
                        "timing",
                        pulse,
                        duration=0.2,
                        offset=Animation.duration / 2,
                    ),
                ),
            ),
        ),
    )
    assert calls == [(360, 0.2, 1)]
    (target,) = scene.lines[0].query("character")
    assert scene.evaluator().at(target.id, 1.2).scale.x == pytest.approx(1.1)
    with pytest.raises(
        ValueError, match=r"LyricRule.duration requires Animation.duration"
    ):
        build_lyric_scene(
            doc,
            tracks=(
                Track(
                    id="cycle",
                    effects=(
                        LyricRule(
                            "character",
                            "timing",
                            ScalePulse(),
                            duration=Animation.duration,
                        ),
                    ),
                ),
            ),
        )
    with pytest.raises(ValueError, match="hook_feather must be nonnegative"):
        build_lyric_scene(
            doc,
            tracks=(
                Track(
                    id="bad",
                    effects=(KaraokeEffects.duotone(feather=-1 * Glyph.font_size),),
                ),
            ),
        )


def test_explicit_transparent_cue_and_unthemed_lyric_keep_their_paints():
    from kara_templater import BarsCue, Paint, PaintPair

    doc = Document.create()
    doc.records.append(
        Line(
            text=CueMarker("lead", "count").markup() + r"{\1c&H00FF00&\k100}A",
            start_time=2000,
            end_time=3000,
        )
    )
    output = []

    def bars(ctx):
        content = BarsCue()(ctx)
        output.extend((node.state.fill, node.state.opacity) for node in content.objects)
        return content

    track = Track(
        id="main",
        cues={
            "count": CuePreset(
                factory=bars,
                colors=PaintPair(after=Paint(fill=BLUE, opacity=0)),
            )
        },
    )
    scene = build_lyric_scene(doc, tracks=(track,), theme=KaraokeTheme(after_fill=RED))
    assert output == [(BLUE, 0)] * 3
    assert scene.lines[0].layout.body.characters[0].object.state.fill == Color(
        0, 255, 0
    )




def test_portable_track_resolves_glyph_and_canvas_lengths_for_body_and_reading():
    from pathlib import Path

    from kara_templater import Canvas, compile_track_hook

    document = Document.create(width=160, height=96)
    document.records.append(Line(text=r"{\k50}A|!x", start_time=500, end_time=1000))
    fonts = ((Path(__file__).parent / "fonts/DejaVuSans.ttf").read_bytes(),)
    layout = {"size": 30, "rubyStyle": {"size": 15}, "track": {"preview": 0}}

    def render(settings):
        return compile_track_hook(document, layout, {"end": 2, "highlight": {
            "type": "wipe", "color": 0xFF220000, **settings,
        }}, fonts=fonts)

    feather = (Glyph.font_size / 10 + 1).clamp(2, 8)
    scanline = {"color": 0x3300FF00, "width": Canvas.height / 12, "softness": 3}
    expected = render({"feather": 4, "rubyFeather": 2.5, "scanline": {**scanline, "width": 8}})
    assert render({"feather": feather, "scanline": scanline}) == expected
    assert render({"feather": feather.to_portable(), "scanline": scanline}) == expected
    with pytest.raises(ValueError, match="requires Note.duration"):
        render({"feather": Note.duration})
