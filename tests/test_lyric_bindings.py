"""Compile fitted glyph and sweep callbacks through the ordinary lyric effect path."""

from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import pytest

from kara_templater import (
    Animation,
    Color,
    GlyphBinding,
    Group,
    Keyframe,
    LyricEffect,
    LyricSegment,
    LyricSource,
    LyricSpan,
    LyricUnit,
    LyricWipe,
    MaterialClip,
    Motion,
    Scene,
    ShaderPaint,
    SweepBinding,
    Track,
    TransitionPreset,
    WipeHighlight,
    _core,
    compile_hook,
)

JUMP = Motion((Keyframe(0), Keyframe(0.1, y=-10), Keyframe(0.2)))


def word(name="word", text="WiM", start=3, end=6):
    return LyricSource(
        name, start, end, text, (LyricUnit(0, len(text), (LyricSegment(start, end),)),)
    )


def test_repeat_order_matches_numeric_effects_and_prepared_seek():
    visits = []

    def jump(hit):
        visits.append(hit)
        return Animation(hit.timing.center, motion=JUMP)

    source = replace(
        word(), units=(LyricUnit(0, 3, (LyricSegment(3, 4), LyricSegment(5, 6))),)
    )
    track = Track(
        (source,),
        font="DejaVu Sans",
        highlight=WipeHighlight(Color.hex("f90"), reverse=True, pacing="notes"),
        bindings=(SweepBinding(LyricSpan(), jump),),
    )
    scene = Scene().add(track)
    measured = scene.measure(track, {"all": LyricSpan()}, sweep="fill")["all"]
    assert visits == []
    expected = tuple(
        LyricEffect(
            g.body_span, target="body", motion=JUMP, clock_offset=g.sweeps[i].center - 3
        )
        for i in range(2)
        for g in reversed(measured.body)
    )
    fixed = Scene().add(replace(track, bindings=(), effects=expected))
    with scene.prepare() as prepared, fixed.prepare() as reference:
        assert prepared.export_hook() == reference.export_hook()
        for t in (5.2, 3.5, 5.2):
            assert prepared.export_hook(start=t, end=t + 0.3) == reference.export_hook(
                start=t, end=t + 0.3
            )
    assert [h.target.text for h in visits] == list("MiWMiW")
    for i, hit in enumerate(visits):
        assert hit.timing.round == i // 3
        assert hit.timing.window == ((3, 4) if i < 3 else (5, 6))
        assert hit.relative(2) == (visits[i + 2] if i % 3 == 0 else None)
        assert hit.relative(-1) == (visits[i - 1] if i % 3 else None)


def test_overlapping_local_windows_keep_independent_ranges_and_channels():
    fill, outline = [], []
    span = LyricSpan("word")
    track = Track(
        (word(text="ABCD"),),
        font="DejaVu Sans",
        highlight=WipeHighlight(Color.hex("fff")),
        wipes=tuple(
            LyricWipe(span.slice(i, i + 2), 4, 7, Color.hex("0fa")) for i in (0, 2)
        ),
        bindings=(
            SweepBinding(span, lambda hit: fill.append(hit) or ()),
            SweepBinding(
                span, lambda hit: outline.append(hit) or (), channel="outline"
            ),
        ),
    )
    scene = Scene().add(track)
    with patch.object(_core, "layout_scene", wraps=_core.layout_scene) as layout:
        scene.to_portable()
        assert layout.call_count == 1
    assert [h.timing.body_range for h in fill] == [(0, 2)] * 2 + [(2, 4)] * 2
    assert fill[1].relative(1) is None
    assert fill[0].timing.enter == fill[2].timing.enter == 4
    assert outline[0].timing.enter == 3
    assert outline[0].relative(3) == outline[3]


def test_fitted_handoffs_batch_nested_tracks_and_materials():
    visits = []

    def paint(ctx):
        visits.append((ctx.target.line, ctx.selection.display))
        assert ctx.relative(-1) is None
        yield Animation(
            ctx.selection.display[0], material=MaterialClip("tint", duration=0.3)
        )
        yield Animation(ctx.target.timing[0], motion=JUMP)

    first = Track(
        (word("first", "A", 2, 3),),
        rows=1,
        preview=2,
        tail=2,
        lane_gap=0,
        font="DejaVu Sans",
        transitions=TransitionPreset(enter="none", exit="none"),
        bindings=(GlyphBinding(LyricSpan(), paint),),
    )
    second = replace(first, source=(word("second", "B", 4, 5),))
    scene = Scene().add(Group((first,), end=4.5), Group((second,), start=2.5))
    scene.register_material(
        ShaderPaint(
            name="tint",
            wgsl="""
fn shade(ink: vec4<f32>, ctx: KaraPaintContext) -> vec4<f32> {
    return vec4<f32>(ink.rgb * ctx.progress, ink.a);
}""",
        )
    )
    with patch.object(_core, "layout_scene", wraps=_core.layout_scene) as layout:
        payload, faces = scene.export_portable()
        assert layout.call_count == 1
    assert visits == [("first", (0, 4)), ("second", (4, 7))]
    assert compile_hook(payload, fonts=faces) == scene.compile_hook()
    assert len(visits) == 4


def test_glyph_selection_uses_caller_fonts_and_skips_spacing():
    visits = []

    def animate(ctx):
        visits.append((ctx.target.text, ctx.index, ctx.relative(1)))
        return Animation(ctx.target.timing[0], motion=JUMP)

    track = Track(
        (word(text="A B"), word("next", "C", 7, 8)),
        fonts=(0,),
        bindings=(GlyphBinding(LyricSpan(), animate),),
    )
    font = Path("tests/fonts/DejaVuSans.ttf").read_bytes()
    scene = Scene().add(track)
    assert scene.compile_hook(fonts=[font])
    assert [(text, index) for text, index, _ in visits] == [
        ("A", 0),
        ("B", 1),
        ("C", 0),
    ]
    assert visits[0][2].text == "B"
    assert visits[1][2] is None


def test_static_path_and_callback_errors():
    base = Track((word(),), font="DejaVu Sans")
    with patch.object(_core, "layout_scene", side_effect=AssertionError):
        assert Scene().add(base).compile_hook()

    def fail(ctx):
        raise LookupError("author error")

    bad = replace(base, bindings=(GlyphBinding(LyricSpan(), fail),))
    with pytest.raises(LookupError, match="author error") as caught:
        Scene().add(bad).compile_hook()
    assert "track (0,), line 'word', glyph 'W'" in caught.value.__notes__[0]
    with pytest.raises(ValueError, match="Scene.to_portable"):
        bad.to_portable()
    with pytest.raises(
        ValueError, match="line word: sweep measurement needs WipeHighlight"
    ):
        Scene().add(
            replace(base, bindings=(SweepBinding(LyricSpan(), fail),))
        ).to_portable()
    with pytest.raises(ValueError, match="no lyric line matches binding"):
        Scene().add(
            replace(base, bindings=(GlyphBinding(LyricSpan("missing"), fail),))
        ).to_portable()


def test_line_scope_looks_ahead_across_syllables_and_keeps_ties_stable():
    source = LyricSource(
        "line",
        3,
        6,
        "ABCD",
        tuple(
            LyricUnit(i, i + 1, (LyricSegment(3 + i * 0.5, 3 + (i + 1) * 0.5),))
            for i in range(4)
        ),
    )
    visited = []

    def hit(ctx):
        ahead = ctx.relative(2)
        visited.append((ctx.target.text, ahead.timing.enter if ahead else None))
        return ()

    track = Track(
        (source,),
        font="DejaVu Sans",
        highlight=WipeHighlight(Color.hex("fff")),
        wipes=(LyricWipe(LyricSpan("line").slice(0, 1), 4, 5, Color.hex("0fa")),),
        bindings=(SweepBinding(LyricSpan(), hit, scope="line"),),
    )
    Scene().add(track).to_portable()
    assert visited == [("B", 4), ("A", 4.5), ("C", None), ("D", None)]


def test_dynamic_material_input_defaults_are_discoverable():
    from kara_templater import PaintInput

    def tint(ctx):
        clip = MaterialClip("tint", arguments=(PaintInput("strength", 0.75),))
        return Animation(ctx.selection.display[0], material=clip)

    track = Track(
        (word(),), font="DejaVu Sans", bindings=(GlyphBinding(LyricSpan(), tint),)
    )
    assert Scene().add(Group((track,))).material_inputs() == {"strength": 0.75}


def test_shared_definitions_keep_order_times_and_independent_track_tables():
    def layered(ctx):
        start = ctx.target.timing.start
        for height in (10, 14, 10):
            motion = Motion((Keyframe(0), Keyframe(0.1, y=-height), Keyframe(0.2)))
            yield Animation(start, motion=motion)

    track = Track(
        (word(),), font="DejaVu Sans", bindings=(GlyphBinding(LyricSpan(), layered),)
    )
    next_track = replace(track, source=(word("next", "A", 8, 10),))
    scene = Scene().add(track, Group((next_track,)))
    payload = scene.to_portable()
    draws = payload["draws"]
    assert isinstance(draws, list)
    first, group = draws
    first_table = first["track"]["output"]["animations"]
    second_table = group["group"]["draws"][0]["track"]["output"]["animations"]
    assert len(first_table["definitions"]) == len(second_table["definitions"]) == 2
    assert [i[-1] for i in first_table["instances"]] == [0, 1, 0] * 3
    assert [i[-2] for i in second_table["instances"]] == [8] * 3
    assert compile_hook(payload)
    first_table["instances"][0][-1] = 42
    with pytest.raises(ValueError, match="unknown animation definition 42"):
        compile_hook(payload)
    first_table["instances"][0][-1] = 0
    first_table["instances"][0][2] = 3
    with pytest.raises(ValueError, match="must match one shaped body glyph"):
        compile_hook(payload)


def test_sweep_duration_and_singing_interval_drive_different_local_keyframes():
    from kara_templater import Interval

    seen = []

    def animate(hit):
        singing = hit.target.timing
        assert singing == Interval(3, 6)
        assert singing.duration == 3
        assert singing.at(0.25) == 3.75
        assert singing.shifted(-1) == Interval(2, 5)
        assert hit.selection.line.timing.duration == hit.selection.timing.duration == 3
        assert hit.selection.display.duration >= 3
        assert hit.timing.window.duration == 1
        duration = hit.timing.duration
        seen.append(duration)
        return Animation(
            hit.timing.enter,
            motion=Motion(
                (Keyframe(0), Keyframe(duration / 2, y=-10), Keyframe(duration))
            ),
        )

    source = replace(
        word(), units=(LyricUnit(0, 3, (LyricSegment(3, 4), LyricSegment(5, 6))),)
    )
    track = Track(
        (source,),
        font="DejaVu Sans",
        highlight=WipeHighlight(Color.hex("f90"), pacing="notes"),
        bindings=(SweepBinding(LyricSpan(), animate),),
    )
    scene = Scene().add(track)
    [line] = scene.layout(include_syllables=True).tracks[0].lines
    assert line.syllables[0].timing.duration == 3
    assert [note.duration for note in line.syllables[0].segments] == [1, 1]
    assert scene.compile_hook()
    assert len(seen) == 6
    assert seen[:3] == pytest.approx(seen[3:])
    assert sum(seen[:3]) == pytest.approx(1)
    assert seen[0] > seen[1]


def test_shared_shader_uses_the_duration_of_each_target():
    from kara_templater import ShaderMotion

    source = LyricSource(
        "line",
        3,
        6,
        "AB",
        (
            LyricUnit(0, 1, (LyricSegment(3, 4),)),
            LyricUnit(1, 2, (LyricSegment(4, 6),)),
        ),
    )
    program = ShaderMotion(
        name="rise",
        wgsl="""
fn offset(p: f32) -> vec2<f32> { return vec2<f32>(0.0, -p * 10.0); }
""",
        arity=0,
    )

    def scene_for(callback):
        track = Track(
            (source,),
            font="DejaVu Sans",
            bindings=(GlyphBinding(LyricSpan(), callback),),
        )
        return Scene().add(track).register_motion(program)

    implicit = scene_for(
        lambda ctx: Animation(ctx.target.timing.start, motion=Motion.shader("rise"))
    )
    explicit = scene_for(
        lambda ctx: Animation(
            ctx.target.timing.start,
            motion=Motion.shader(
                "rise",
                duration=ctx.target.timing.duration,
            ),
        )
    )
    payload = implicit.to_portable()
    assert len(payload["draws"][0]["track"]["output"]["animations"]["definitions"]) == 1
    assert compile_hook(payload) == explicit.compile_hook()


def test_shared_measurement_preserves_callback_order_across_different_scopes():
    visits = []

    def visit(name):
        def build(ctx):
            visits.append((name, ctx.target.text, ctx.selection))
            return ()

        return build

    track = Track(
        (word(text="AB"),),
        font="DejaVu Sans",
        highlight=WipeHighlight(Color.hex("fff"), reverse=True),
        bindings=(
            SweepBinding(LyricSpan(), visit("round")),
            GlyphBinding(LyricSpan(), visit("glyph")),
            SweepBinding(LyricSpan(), visit("line"), scope="line"),
        ),
    )
    Scene().add(track).to_portable()
    assert [(name, text) for name, text, _ in visits] == [
        ("round", "B"),
        ("round", "A"),
        ("glyph", "A"),
        ("glyph", "B"),
        ("line", "B"),
        ("line", "A"),
    ]
    assert visits[0][2] is visits[-1][2]
    assert visits[0][2] is not visits[2][2]


def test_material_definition_values_are_captured_for_each_instance():
    color = [0.0, 0.5, 1.0]
    tint = MaterialClip("tint", arguments=(color,))

    def paint(ctx):
        color[0] = float(ctx.index % 2)
        return Animation(ctx.target.timing.start, material=tint)

    track = Track(
        (word(),), font="DejaVu Sans", bindings=(GlyphBinding(LyricSpan(), paint),)
    )
    payload = Scene().add(track).to_portable()
    draws = payload["draws"]
    assert isinstance(draws, list)
    animations = draws[0]["track"]["output"]["animations"]
    assert [item[-1] for item in animations["instances"]] == [0, 1, 0]
    assert [d["material"]["arguments"][0][0] for d in animations["definitions"]] == [
        0,
        1,
    ]
