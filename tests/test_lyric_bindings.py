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
    PostSweep,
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
    fitted = scene_for(
        lambda ctx: Motion.shader("rise", start=0.2, duration=0.3).during(
            ctx.target.timing
        )
    )
    assert compile_hook(payload) == explicit.compile_hook() == fitted.compile_hook()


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


def test_timed_dissolve_example_uses_one_style_and_seven_windows():
    from examples.timed_dissolve import build

    scene = build()
    wire = scene.to_portable()
    draws = wire["draws"]
    assert isinstance(draws, list)
    table = draws[0]["track"]["output"]["animations"]
    assert len(table["definitions"]) == 1
    rows = table["instances"]
    assert [row[3] for row in rows] == pytest.approx(
        [1.17, 1.72, 1.92, 2.44, 2.72, 3.14, 3.34]
    )
    assert [row[5] for row in rows] == pytest.approx(
        [0.55, 0.20, 0.52, 0.28, 0.42, 0.20, 0.20]
    )
    with scene.prepare() as prepared:
        assert prepared.export_hook() == compile_hook(wire)
        late = prepared.export_hook(start=3.4, end=3.7)
        assert prepared.export_hook(start=1.4, end=1.7) != late
        assert prepared.export_hook(start=3.4, end=3.7) == late


def test_schedule_can_retime_and_chain_effects():
    from kara_templater import Interval, StippleDissolve

    window = Interval(2, 3)
    jump = JUMP.during(window)
    assert jump.motion is not None
    assert jump.interval == window
    assert jump.end == 3
    assert JUMP.at(2).end == 2.2
    assert Motion.shader("rise", start=0.25, duration=0.5).at(2).end == 2.75
    assert Motion.shader("rise", start=0.25).during(window).end == 3
    tint = MaterialClip("tint", start=0.25, end=0.5)
    assert tint.at(2).end == 2.5
    assert tint.during(window).end == 3
    peel = StippleDissolve(lifetime=3).at(jump.end, duration=0.25)
    assert peel.end == 3.25
    with pytest.raises(ValueError, match="explicit duration"):
        _ = MaterialClip("tint").at(1).end
    for effect in (JUMP, tint, StippleDissolve()):
        with pytest.raises(ValueError, match="positive"):
            effect.during(Interval(2, 2))


def test_whole_cell_dissolve_accepts_short_lines_and_reverse_multi_glyph_units():
    from examples.timed_dissolve import disappear

    track = Track(
        (word(text="WiM"), word("short", "A", 8, 9)),
        font="DejaVu Sans",
        highlight=WipeHighlight(Color.hex("f90"), reverse=True),
        tail=0.6,
        bindings=(SweepBinding(LyricSpan(), disappear, scope="line"),),
    )
    scene = Scene().add(track)
    wire = scene.to_portable()
    draws = wire["draws"]
    assert isinstance(draws, list)
    rows = draws[0]["track"]["output"]["animations"]["instances"]
    assert [row[1] for row in rows] == [2, 1, 0, 0]
    assert [row[3] for row in rows[1:]] == pytest.approx([6, 6.2, 9])
    assert rows[0][3] + rows[0][5] == pytest.approx(6)
    assert compile_hook(wire)


def test_repeated_sweep_requires_choosing_one_dissolve_per_cell():
    from kara_templater import StippleDissolve

    dust = StippleDissolve()
    source = replace(
        word(), units=(LyricUnit(0, 3, (LyricSegment(3, 4), LyricSegment(5, 6))),)
    )
    track = Track(
        (source,),
        font="DejaVu Sans",
        highlight=WipeHighlight(Color.hex("f90"), pacing="notes"),
        bindings=(
            SweepBinding(LyricSpan(), lambda hit: dust.during(hit.timing.interval)),
        ),
    )
    with pytest.raises(ValueError, match="multiple dissolves"):
        Scene().add(track).compile_hook()

    def animate(hit):
        yield JUMP.at(hit.timing.center)
        if hit.timing == hit.target.sweeps[-1]:
            yield dust.during(hit.timing.interval)

    chosen = replace(track, bindings=(SweepBinding(LyricSpan(), animate),))
    assert Scene().add(chosen).compile_hook()


def test_dissolve_without_wipe_and_bad_windows():
    from kara_templater import StippleDissolve

    dust = StippleDissolve()

    def make_scene(start):
        track = Track(
            (word(),),
            font="DejaVu Sans",
            tail=0.5,
            bindings=(
                GlyphBinding(LyricSpan(), lambda ctx: dust.at(start + ctx.index * 0.1)),
            ),
        )
        return Scene().add(track)

    scene = make_scene(6)
    wire = scene.to_portable()
    assert compile_hook(wire)
    draws = wire["draws"]
    assert isinstance(draws, list)
    draws[0]["track"]["output"]["animations"]["instances"][0].append(-1)
    with pytest.raises(ValueError, match="duration must be finite and positive"):
        compile_hook(wire)
    assert make_scene(6.8).compile_hook()
    with pytest.raises(ValueError, match="before fitted display"):
        make_scene(-1).compile_hook()


def test_fitted_keyframes_and_material_share_one_definition_for_different_durations():
    from kara_templater import Interval

    tint = MaterialClip("tint", start=0.25, end=1.25)
    program = ShaderPaint(
        "tint",
        """
fn shade(ink: vec4<f32>, ctx: KaraPaintContext) -> vec4<f32> {
    return vec4<f32>(ink.rgb * ctx.progress, ink.a);
}""",
    )

    def fitted(ctx):
        window = Interval(3, 3 + 0.25 * (ctx.index + 1))
        return Animation(
            window.start, motion=JUMP, material=tint, duration=window.duration
        )

    def expanded(ctx):
        d = 0.25 * (ctx.index + 1)
        jump = Motion((Keyframe(0), Keyframe(d / 2, y=-10), Keyframe(d)))
        return Animation(3, motion=jump, material=MaterialClip("tint", duration=d))

    def scene_for(callback):
        track = Track(
            (word(),),
            font="DejaVu Sans",
            bindings=(GlyphBinding(LyricSpan(), callback),),
        )
        return Scene().add(track).register_material(program)

    wire = scene_for(fitted).to_portable()
    draws = wire["draws"]
    assert isinstance(draws, list)
    assert len(draws[0]["track"]["output"]["animations"]["definitions"]) == 1
    assert compile_hook(wire) == scene_for(expanded).compile_hook()


def test_neighbour_and_named_phrase_clocks_share_the_fitted_measurement():
    visits = []
    ref = LyricSpan.text("reply", "M")

    def leave(hit):
        other = hit.relative_line(1)
        assert hit.relative_line(0) is hit.selection
        named = hit.references["accent"]
        assert named.line.id == "reply"
        assert named.body[0].text == "M"
        if hit.index == 0:
            assert hit.relative(1).references["accent"] is named
        visits.append((hit.target.line, hit.line_index, named))
        if other is None:
            assert hit.relative_line(-1).line.id == "lead"
            return ()
        assert hit.relative_line(-1) is None
        assert other.line.id == "reply"
        return JUMP.during(named.body[0].sweeps[0].interval)

    track = Track(
        (word("lead", "AB", 1, 2), word("reply", "WM", 2.1, 4)),
        font="DejaVu Sans",
        rows=1,
        preview=0,
        tail=0,
        highlight=WipeHighlight(Color.hex("fc0")),
        bindings=(SweepBinding(LyricSpan(), leave, references={"accent": ref}),),
    )
    with patch.object(_core, "layout_scene", wraps=_core.layout_scene) as layout:
        scene = Scene().add(track)
        payload = scene.to_portable()
        assert layout.call_count == 1
    assert [index for _, index, _ in visits] == [0, 0, 1, 1]
    assert all(span is visits[0][2] for _, _, span in visits)
    assert compile_hook(payload)
    assert scene.layout() == Scene().add(replace(track, bindings=())).layout()


def test_named_reference_needs_one_line_and_does_not_bind_the_reference():
    source = (word("first", "AB", 1, 2), word("second", "XY", 3, 4))
    seen = []

    def animate(ctx):
        seen.append(ctx.target.text)
        assert ctx.relative_line(1) is None
        return JUMP.at(ctx.references["other"].line.timing.start)

    binding = GlyphBinding(
        LyricSpan("first"), animate, references={"other": LyricSpan("second")}
    )
    track = Track(source, font="DejaVu Sans", bindings=(binding,))
    assert Scene().add(track).compile_hook()
    assert seen == ["A", "B"]
    invalid = replace(binding, references={"other": LyricSpan()})
    with pytest.raises(ValueError, match="reference 'other' matches 2 lines"):
        Scene().add(replace(track, bindings=(invalid,))).to_portable()


def test_handoff_example_delays_last_pair_without_reserving_the_row():
    from examples.timed_dissolve import build

    scene = build(handoff=True)
    first, second = scene.layout().tracks[0].lines
    assert first.display.end < second.display.start < second.timing.start
    wire = scene.to_portable()
    draws = wire["draws"]
    assert isinstance(draws, list)
    table = draws[0]["track"]["output"]["animations"]
    pair = [
        row
        for row in table["instances"]
        if row[0] == first.source_record
        and row[1] >= 5
        and "dissolve" in table["definitions"][row[4]]
    ]
    assert [row[3] for row in pair] == pytest.approx([3.4, 3.7])
    assert [row[5] for row in pair] == pytest.approx([0.3, 0.3])
    assert compile_hook(wire)


def test_post_sweep_portable_and_invalid_clocks():
    assert "exitTiming" not in TransitionPreset().to_portable()
    post = PostSweep(lag=2, at="enter", delay=.04, tail_step=.15)
    preset = TransitionPreset(exit="unwrite", exit_duration=.43, exit_timing=post)
    assert preset.to_portable()["exitTiming"] == {
        "lag": 2, "at": "enter", "delay": .04, "tailStep": .15,
    }
    with pytest.raises(ValueError, match="lag"):
        PostSweep(lag=-1)
    with pytest.raises(ValueError, match="delay"):
        PostSweep(delay=float("nan"))
    with pytest.raises(ValueError, match="tail_step"):
        PostSweep(tail_step=-.1)
    track = Track((word(),), font="DejaVu Sans", transitions=preset)
    with pytest.raises(ValueError, match="WipeHighlight"):
        Scene().add(track).layout()
    track = replace(track, highlight=WipeHighlight(Color.hex("f90")))
    for invalid in (
        replace(track, vertical=True),
        replace(track, transitions=replace(preset, exit="converge_out")),
        replace(track, transitions=replace(preset, exit_unit="character")),
        replace(track, transitions=replace(preset, exit_duration=0)),
    ):
        with pytest.raises(ValueError, match="PostSweep"):
            Scene().add(invalid).layout()


def test_post_sweep_independent_fill_and_tail_reserve():
    span = LyricSpan("word")
    track = Track(
        (word(),), font="DejaVu Sans", tail=0,
        highlight=WipeHighlight(Color.hex("f90"), edge_duration=0),
        wipes=(LyricWipe(span, 6., 7., Color.hex("ccc")),),
        transitions=TransitionPreset(
            exit="utopia", exit_timing=PostSweep(lag=2, at="enter", delay=.05, tail_step=.2),
            exit_duration=.42,
        ),
    )
    scene = Scene(end=8).add(track)
    hit = scene.measure(track, {"all": span}, sweep="fill")["all"]
    assert hit.display.end == pytest.approx(7 + .2 + .05 + .42)
    assert hit.body[-1].sweeps[-1].complete == pytest.approx(7)
    with scene.prepare() as prepared:
        assert prepared.export_hook() == compile_hook(scene.to_portable())
        assert prepared.export_hook(start=6.8, end=7.8)


@pytest.mark.parametrize("reverse", [False, True])
def test_slanted_sweep_times_follow_overlapping_ink(reverse: bool):
    line = LyricSource("pair", 1, 3, "HH", (LyricUnit(0, 2, (LyricSegment(1, 3),)),))
    track = Track(
        (line,), font="DejaVu Sans", size=96,
        highlight=WipeHighlight(Color.hex("f90"), angle=45, reverse=reverse),
    )
    hit = Scene().add(track).measure(track, {"pair": LyricSpan("pair")}, sweep="fill")["pair"]
    a, b = (glyph.sweeps[0] for glyph in hit.body)
    if reverse:
        a, b = b, a
    assert a.enter == pytest.approx(1)
    assert a.center < b.enter < a.complete < b.center
    assert b.complete == pytest.approx(3)
