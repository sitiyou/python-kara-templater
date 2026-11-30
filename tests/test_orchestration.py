"""Complete Document → lyric allocation → common Scene compilation contracts."""

from dataclasses import dataclass, field, replace

import pytest

from kara_templater import (
    BarsCue,
    CueMarker,
    CuePreset,
    Document,
    FadeIn,
    FadeOut,
    Jump,
    KaraokeRows,
    Layout,
    Line,
    LyricAnimationContext,
    LyricRule,
    Scene,
    SceneCompileError,
    Style,
    TextCue,
    Track,
    Vec2,
    build_lyric_scene,
)


def document():
    doc = Document.create(
        width=640,
        height=360,
        styles=(
            Style(name="Main", fontname="DejaVu Sans", fontsize=32, shadow=0),
            Style(name="Harmony", fontname="DejaVu Sans", fontsize=24, shadow=0),
        ),
    )
    for start, end, style in (
        (1000, 2000, "Main"),
        (2000, 3000, "Main"),
        (2500, 3500, "Main"),
        (1000, 3000, "Harmony"),
    ):
        doc.records.append(
            Line(
                start_time=start,
                end_time=end,
                style=style,
                text=rf"{{\k{(end - start) // 20}}}AB|ab{{\k{(end - start) // 20}}}CD|cd",
            )
        )
    return doc


def main(**changes):
    return replace(
        Track(
            id="main",
            source=lambda source: source.style == "Main",
            layout=Layout(rows=2, position=Vec2(50, 200), gap=70),
            # These overlapping fixtures need the full tail to be reducible.
            tail=1.0,
            effects=(
                LyricRule("line", "enter", FadeIn(), duration=0.2),
                LyricRule("line", "exit", FadeOut(), duration=0.2),
            ),
        ),
        **changes,
    )


def test_default_preview_starts_five_seconds_before_an_isolated_line():
    doc = Document.create(styles=(Style(name="Solo", fontname="DejaVu Sans"),))
    doc.records.append(Line(start_time=12000, end_time=13000, style="Solo", text=r"{\k100}A"))
    scene = build_lyric_scene(doc, tracks=(Track(id="solo"),))
    plan, = scene.plans
    assert plan.placement.display.start == 7
    assert plan.source.display.start == 12


def test_two_tracks_share_only_scene_and_keep_timing_source():
    doc = document()
    original = doc.dumps()
    harmony = Track(
        id="harmony",
        source=lambda source: source.style == "Harmony",
        layout=Layout(position=Vec2(80, 20)),
    )
    scene = build_lyric_scene(doc, tracks=(main(), harmony))
    assert isinstance(scene, Scene)
    assert [p.placement.row for p in scene.plans] == [0, 1, 0, 0]
    assert [p.placement.display.start for p in scene.plans] == pytest.approx(
        [0, 0, 2.2, 0]
    )
    assert scene.plans[2].source.lyrics.units[0].segments[0].timing.start == 2.5
    assert scene.plans[3].line.state.position.y < scene.plans[0].line.state.position.y
    result = scene.ass.compile()
    assert result.event_count > 1
    assert all(isinstance(obj, type(scene.lines[0])) for obj in scene.objects)
    assert len(scene.replace_records) == 4
    assert doc.dumps() == original
    assert len([line for line in result.document.lines if line.comment]) == 4
    assert (
        build_lyric_scene(doc, tracks=(main(layout=Layout(rows=3)),))
        .plans[2]
        .placement.row
        == 2
    )


def test_default_track_alternates_bottom_rows_and_scales_margins():
    scene = build_lyric_scene(
        document(), tracks=(Track(id="main", source=lambda s: s.style == "Main"),)
    )
    upper, lower, again = scene.plans
    assert [p.placement.row for p in scene.plans] == [0, 1, 0]
    a, b = upper.layout_request.bounds, lower.layout_request.bounds
    left = upper.placement.position.x + a.left
    right = 640 - (lower.placement.position.x + b.right)
    assert left == pytest.approx(right)
    assert left > 50 / 3
    pad = document().styles["Main"].outline
    upper_body = upper.line.layout.body.bounds
    lower_body = lower.line.layout.body.bounds
    assert lower.placement.position.y + (lower_body.top + lower_body.height) + pad == pytest.approx(340)
    assert lower.placement.position.y + lower.layout_request.bounds.top - (
        upper.placement.position.y + (upper_body.top + upper_body.height)
    ) == pytest.approx(15 + pad + lower.line.layout.ruby[0].layout.characters[0].object.state.border)
    assert again.placement.position.x + again.layout_request.bounds.center == pytest.approx(320)


@pytest.mark.parametrize("placement", ["inline", "independent"])
def test_default_track_starts_a_new_page_at_a_count_in(placement):
    doc = document()
    _, second, third, _ = doc.lines
    second.start_time, second.end_time = 4000, 5000
    third.start_time, third.end_time = 5000, 6000
    second.text = CueMarker("entrance", "bars", placement=placement).markup() + second.text
    track = Track(id="main", source=lambda s: s.style == "Main",
                  cues={"bars": CuePreset(factory=BarsCue(), lead=1, duration=1)})
    plans = build_lyric_scene(doc, tracks=(track,)).plans
    assert [p.placement.row for p in plans] == [0, 0, 1]
    assert plans[0].placement.display.end <= plans[1].placement.display.start


def test_top_grid_only_reserves_headroom_for_present_readings():
    doc = document()
    first, second, *_ = doc.lines
    second.text = r"{\k100}ABCD"
    track = main(layout=KaraokeRows(rows=1, anchor="top"), effects=(),
                 source=lambda s: s.style == "Main" and s.display.start <= 2)
    annotated, plain = build_lyric_scene(doc, tracks=(track,)).plans
    assert annotated.line.layout.ruby and not plain.line.layout.ruby
    assert annotated.placement.position.y > plain.placement.position.y
    first.text = second.text
    without_readings = build_lyric_scene(doc, tracks=(track,)).plans[0]
    larger_gap = build_lyric_scene(doc, tracks=(replace(track, ruby_gap=16),)).plans[0]
    assert larger_gap.placement.position.y == without_readings.placement.position.y


def test_source_can_have_multiple_views_but_is_replaced_only_once_and_regenerates():
    doc = document()
    track = main(source=lambda source: source.style == "Harmony", effects=(*(()),))
    scene = build_lyric_scene(
        doc,
        tracks=(track, replace(track, id="copy", layout=Layout(position=Vec2(80, 20)))),
    )
    assert len(scene.lines) == 2
    assert scene.lines[0].id != scene.lines[1].id
    assert scene.lines[0].origin is not None
    assert scene.lines[1].origin is not None
    assert scene.lines[0].origin.sources == scene.lines[1].origin.sources
    assert len(scene.replace_records) == 1
    output = scene.ass.compile()
    again = build_lyric_scene(
        output.document,
        tracks=(track, replace(track, id="copy", layout=Layout(position=Vec2(80, 20)))),
    )
    assert again.ass.compile().document.dumps() == output.document.dumps()


def test_track_tempo_reserves_the_same_interval_that_the_cue_factory_draws():
    doc = document()
    record = next(line for line in doc.lines if line.style == "Main")
    record.text = CueMarker("intro", "bars").markup() + record.text
    preset = CuePreset(factory=BarsCue(), steps=(0, 1))
    scene = build_lyric_scene(doc, tracks=(main(cues={"bars": preset}, preview=0),), bpm=300)
    plan = scene.plans[0]
    cue, = (child for child in plan.line.children if "/cue:" in child.id)
    assert plan.placement.display.start == cue.lifetime.start == pytest.approx(.2)
    assert cue.lifetime.end == plan.layout_request.timing.start == 1


def test_inline_cue_is_reserved_independent_cue_keeps_own_lifetime_and_position():
    doc = document()
    record = next(line for line in doc.lines if line.style == "Main")
    record.text = (
        CueMarker("inline", "bars").markup()
        + CueMarker("separate", "text", placement="independent").markup()
        + record.text
    )
    presets = {
        "bars": CuePreset(factory=BarsCue(width=35, height=20), lead=0.8, duration=0.8),
        "text": CuePreset(
            factory=TextCue(labels=("3", "2", "1"), font_size=20),
            lead=1,
            duration=1,
            position=Vec2(500, 30),
        ),
    }
    scene = build_lyric_scene(doc, tracks=(main(cues=presets, preview=0),))
    first = scene.plans[0]
    assert first.layout_request.reserved is not None
    assert first.layout_request.reserved.start == pytest.approx(0.2)
    assert first.placement.display.start == pytest.approx(0.2)
    assert len(first.line.query("cue")) == 2
    assert len(first.line.independent) == 1
    separate = first.line.independent[0]
    assert separate.state.position == Vec2(500, 30)
    assert separate.lifetime.start == 0
    assert separate in scene.objects
    assert first.line.lifetime.start > separate.lifetime.start
    assert scene.ass.compile().event_count > 1


def test_semantic_copy_retargets_nodes_and_preserves_source_timing():
    scene = build_lyric_scene(document(), tracks=(main(effects=(*(()),)),))
    original = scene.lines[0]
    clone = original.copy(id="copy", delay=5, offset=Vec2(10, 0))
    assert clone.targets[0].timing == original.targets[0].timing
    assert clone.targets[0].node_id == "copy"
    bound = clone.bind(LyricRule("syllable", "timing", Jump()))
    evaluator = Scene(document()).add(bound).evaluator()
    target = clone.query("character")[0]
    baseline = Scene(document()).add(clone).evaluator().at(target.node_id, 6.25)
    assert evaluator.at(target.node_id, 6.25).position == baseline.position + Vec2(
        0, -12
    )
    assert clone.origin == original.origin


def test_custom_allocator_is_called_once_with_complete_input_and_validated():
    calls = []

    class Custom(Layout):
        def allocate(self, lines, context):
            calls.append((lines, context))
            # An arbitrary overlapping free layout is permitted by the engine.
            return tuple(
                replace(p, row=None, position=Vec2(100, 100))
                for p in super().allocate(lines, context)
            )

    scene = build_lyric_scene(document(), tracks=(main(layout=Custom(rows=3)),))
    assert len(calls) == 1
    assert len(calls[0][0]) == 3
    assert all(plan.placement.row is None for plan in scene.plans)

    class Broken(Layout):
        def allocate(self, lines, context):
            return ()

    with pytest.raises(ValueError, match="missing placements"):
        build_lyric_scene(document(), tracks=(main(layout=Broken()),))


def test_allocator_mutable_configuration_is_isolated_between_preparations():
    @dataclass(frozen=True)
    class Remembering(Layout):
        history: list[str] = field(default_factory=list)

        def allocate(self, lines, context):
            self.history.extend(line.id for line in lines)
            return tuple(
                replace(placement, position=Vec2(len(self.history), 40))
                for placement in super().allocate(lines, context)
            )

    allocator = Remembering(rows=3)
    configuration = main(layout=allocator)
    source = document()
    original = source.dumps()
    first = build_lyric_scene(source, tracks=(configuration,))
    second = build_lyric_scene(source, tracks=(configuration,))
    assert allocator.history == []
    assert all(plan.placement.position == Vec2(3, 40) for plan in first.plans)
    assert [plan.placement for plan in first.plans] == [
        plan.placement for plan in second.plans
    ]
    assert first.lines[0] is not second.lines[0]
    assert source.dumps() == original
    assert first.ass.compile().document.dumps() == second.ass.compile().document.dumps()


def test_removing_all_tracks_restores_sources_without_losing_unrelated_events():
    source = document()
    output = build_lyric_scene(source, tracks=(main(),)).ass.compile().document
    restored = build_lyric_scene(output, tracks=()).ass.compile().document
    assert [line.serialize() for line in restored.lines if not line.comment] == [
        line.serialize() for line in source.lines if not line.comment
    ]


def test_unselected_animated_ass_is_retained_without_projection():
    doc = document()
    unrelated = Line(
        style="Harmony",
        start_time=1000,
        end_time=2000,
        text=r"{\move(0,0,50,50)\k100}native",
    )
    doc.records.append(unrelated)
    result = build_lyric_scene(doc, tracks=(main(),)).ass.compile()
    assert any(
        event.text == unrelated.text and not event.comment
        for event in result.document.lines
    )


def test_timing_rule_extent_participates_in_layout_before_binding():
    rules = (LyricRule("line", "timing", Jump(), duration=2),)
    with pytest.raises(
        ValueError, match="required timing/animation intervals overlap"
    ):
        build_lyric_scene(document(), tracks=(main(effects=(*(rules),)),))
    scene = build_lyric_scene(
        document(), tracks=(main(effects=(*(rules),), layout=Layout(rows=3)),)
    )
    assert scene.lines[0].animations[0].duration == 2
    assert scene.plans[0].placement.display.end >= 3


def test_explicit_cross_track_measurements_are_available_to_override():
    doc = document()
    main_scene = build_lyric_scene(doc, tracks=(main(),))
    references = tuple(plan.layout_request for plan in main_scene.plans)
    inspected = []

    class Coordinated(Layout):
        def allocate(self, lines, context):
            inspected.extend(context.other_lines)
            return super().allocate(lines, context)

    harmony = Track(
        id="harmony",
        source=lambda source: source.style == "Harmony",
        layout=Coordinated(),
        references=references,
    )
    build_lyric_scene(doc, tracks=(harmony,))
    assert tuple(inspected) == references


def test_inline_cue_factory_runs_once_and_copy_keeps_independent_anchors():
    from kara_templater import CueContent, CueContext, Lifetime, LyricLine, ObjectGroup

    calls = []

    def factory(context: CueContext) -> CueContent:
        calls.append(context)
        return BarsCue(width=30, height=20)(context)

    doc = document()
    record = next(line for line in doc.lines if line.style == "Main")
    record.text = CueMarker("lead", "bars").markup() + record.text
    scene = build_lyric_scene(
        doc, tracks=(main(cues={"bars": CuePreset(factory=factory)}),)
    )
    assert len(calls) == 1
    first = scene.lines[0]
    standalone = ObjectGroup(id="separate", lifetime=Lifetime(0, 1), children=())
    line = LyricLine.from_layout(first.layout, independent=(standalone,))
    copied = line.copy(id="copy", delay=2).bind(
        LyricRule("cue", "enter", FadeIn(), duration=0.2)
    )
    assert copied.independent[0].lifetime == Lifetime(2, 3)
    assert copied.independent[0].at(2.1).opacity == pytest.approx(0.5)
    assert copied.query("cue")[0].node_id == copied.independent[0].id


def test_zero_duration_timing_is_not_replaced_with_the_display_interval():
    doc = document()
    record = next(line for line in doc.lines if line.style == "Main")
    record.text = r"{\k0}Zero"
    scene = build_lyric_scene(doc, tracks=(main(effects=(*(()),)),))
    first = scene.plans[0]
    assert first.layout_request.timing.start == first.layout_request.timing.end == 1
    assert first.line.query("syllable")[0].timing[0].start == 1
    assert first.line.query("syllable")[0].timing[0].end == 1
    assert first.placement.display.start < first.placement.display.end


def test_cross_track_timing_anchor_is_explicit_and_participates_in_occupancy():
    doc = document()
    harmony = build_lyric_scene(
        doc,
        tracks=(
            Track(
                id="harmony",
                source=lambda source: source.style == "Harmony",
            ),
        ),
    )
    anchor = harmony.lines[0].query("line")[0]
    rule = LyricRule("line", anchor, Jump(), hold=False)
    scene = build_lyric_scene(
        doc, tracks=(main(layout=Layout(rows=3), effects=(*((rule,)),)),)
    )
    for plan in scene.plans:
        assert plan.placement.display.start <= 1
        assert plan.placement.display.end >= 3
        assert plan.line.at(2).position == plan.line.state.position + Vec2(0, -12)
    assert scene.plans[2].layout_request.timing.start == 2.5
    assert scene.plans[2].line.query("line")[0].timing[0].start == 2.5
    # The anchor is source data, so the referenced visual need not be in this Scene.
    assert all(plan.track_id == "main" for plan in scene.plans)


def test_custom_allocator_bypasses_builtin_capacity_and_preserves_positions():
    from kara_templater import LayoutContext, LineLayoutRequest, Placement

    class FreeLayout(Layout):
        def allocate(
            self, lines: tuple[LineLayoutRequest, ...], context: LayoutContext
        ) -> tuple[Placement, ...]:
            return tuple(
                Placement(item.id, Vec2(25 + index * 120, 80), item.requested_display)
                for index, item in enumerate(lines)
            )

    doc = document()
    with pytest.raises(ValueError, match="occupied"):
        build_lyric_scene(doc, tracks=(main(layout=Layout(rows=1)),))
    scene = build_lyric_scene(doc, tracks=(main(layout=FreeLayout(rows=1)),))
    assert [plan.placement.position for plan in scene.plans] == [
        Vec2(25, 80),
        Vec2(145, 80),
        Vec2(265, 80),
    ]
    assert all(plan.placement.row is None for plan in scene.plans)
    assert all(plan.placement.display == plan.layout_request.requested_display for plan in scene.plans)


def test_prepared_lyrics_remain_editable_and_share_native_tween_compilation():
    from kara_templater import PINK, ObjectGroup, StatePatch, TextObject, Tween

    source = document()
    original = source.dumps()
    calls: list[str] = []

    def factory(line):
        calls.append(line.id)
        return line

    config = main(
        source=lambda source: source.style == "Harmony",
        effects=(*((
            LyricRule(
                "character",
                "timing",
                Tween(StatePatch(scale=Vec2(1.5, 1.5), border=3)),
            ),
        )), factory,),
        
    )
    scene = build_lyric_scene(source, tracks=(config,))
    line = scene.lines[0]
    group = line.children[0]
    assert isinstance(group, ObjectGroup)
    child = group.children[0]
    assert isinstance(child, TextObject)
    assert child.origin is not None and child.origin.sources
    edited = replace(child, text="Z", state=replace(child.state, fill=PINK))
    scene.objects[0] = replace(
        line,
        children=(
            replace(group, children=(edited, *group.children[1:])),
            *line.children[1:],
        ),
    )
    state = scene.evaluator().at(edited.id, 1.5)
    assert state.fill == PINK
    assert state.scale == Vec2(1.25, 1.25)
    assert state.border == 2.5
    native = scene.ass.compile(native_tweens=True)
    sampled = scene.ass.compile()
    assert any(
        r"\t(" in event.text and event.text.endswith("Z")
        for event in native.document.lines
        if not event.comment
    )
    assert any(
        event.text.endswith("Z")
        for event in sampled.document.lines
        if not event.comment
    )
    assert calls == [line.id]
    assert child.text == "A" and child.state.fill != PINK
    assert (
        line.query("character")[0].timing
        == scene.lines[0].query("character")[0].timing
    )
    assert source.dumps() == original


def test_layout_translation_moves_body_and_ruby_without_mutating_source():
    source = Document.create(
        width=320,
        height=180,
        styles=(Style(fontname="DejaVu Sans", fontsize=24, outline=0, shadow=0),),
    )
    source.records.append(Line(text=r"{\k100}AB|ab", start_time=1000, end_time=2000))
    original = source.dumps()
    config = Track(id="lyrics", preview=0, tail=0, layout=Layout(position=Vec2(30, 40)))
    baseline = build_lyric_scene(source, tracks=(config,))
    shifted = build_lyric_scene(
        source, tracks=(replace(config, layout=Layout(position=Vec2(50, 70))),)
    )
    before = baseline.evaluator()
    after = shifted.evaluator()
    for target in baseline.lines[0].query("character", "ruby"):
        assert after.at(target.node_id, 1.5).position == before.at(
            target.node_id, 1.5
        ).position + Vec2(20, 30)
    from kara_templater._raster import rasterize

    a = rasterize(baseline.ass.compile().document.dumps(), 1500, (320, 180)).rgba
    b = rasterize(shifted.ass.compile().document.dumps(), 1500, (320, 180)).rgba
    assert any(a[3::4])
    for y in range(150):
        assert (
            b[((y + 30) * 320 + 20) * 4 : ((y + 30) * 320 + 320) * 4]
            == a[(y * 320) * 4 : (y * 320 + 300) * 4]
        )
    assert source.dumps() == original


def test_display_keyframe_factory_keeps_original_window_when_other_rule_extends_it():
    from kara_templater import StateKeyframe, StatePatch, Timeline, TimeSpan

    source = Document.create(styles=(Style(fontname="DejaVu Sans", fontsize=24),))
    source.records.append(Line(text=r"{\k100}{\k100}A", start_time=0, end_time=2000))
    original = source.dumps()
    durations = []

    def keyframes(timing: LyricAnimationContext):
        duration = timing.line.lifetime.end - timing.line.lifetime.start
        durations.append(duration)
        return (
            Timeline()
            .keyframes(StateKeyframe(duration, StatePatch(opacity=0)))
            .animation
        )

    def original_display(line, target):
        return (TimeSpan(line.lifetime.start, line.lifetime.end),)

    # An animation spanning the source display window uses that explicit clock.
    # "enter" instead reserves a pre-timing entrance, which is a different rule.
    rule = LyricRule("line", original_display, keyframes)
    config = Track(id="lyrics", preview=0, tail=0, effects=(rule,))
    baseline = build_lyric_scene(source, tracks=(config,))
    extended = build_lyric_scene(
        source,
        tracks=(
            replace(
                config,
                effects=(
                    rule,
                    LyricRule("character", "timing", Jump(), duration=1.2),
                ),
            ),
        ),
    )
    assert durations == [2, 2]
    assert baseline.lines[0].lifetime.end == 2
    assert extended.lines[0].lifetime.end == pytest.approx(2.2)
    for time, opacity in ((1, 0.5), (0.5, 0.75), (2, 0), (2.1, 0)):
        assert baseline.lines[0].at(time).opacity == pytest.approx(opacity)
        assert extended.lines[0].at(time).opacity == pytest.approx(opacity)
    with pytest.raises(SceneCompileError, match="frame sampling"):
        extended.ass.compile()
    assert durations == [2, 2]
    assert source.dumps() == original


def test_track_style_overrides_are_measured_before_allocation_and_leave_source_intact():
    source = Document.create(
        styles=(Style(fontname="DejaVu Sans", fontsize=24, outline=0, shadow=0),)
    )
    source.records.append(Line(text=r"{\k100}AB|ab", start_time=1000, end_time=2000))
    original = source.dumps()
    sizes = []

    class InspectLayout(Layout):
        def allocate(self, lines, context):
            sizes.append(lines[0].bounds)
            return super().allocate(lines, context)

    config = Track(id="lyrics", layout=InspectLayout(), preview=0, tail=0)
    small = build_lyric_scene(source, tracks=(config,))
    larger_style = replace(source.styles["Default"], fontsize=40)
    large = build_lyric_scene(source, tracks=(replace(config, styles=(larger_style,)),))
    assert sizes[1].width > sizes[0].width
    assert sizes[1].height > sizes[0].height
    assert [c.object.font_size for c in small.lines[0].layout.body.characters] == [
        24,
        24,
    ]
    assert [c.object.font_size for c in large.lines[0].layout.body.characters] == [
        40,
        40,
    ]
    assert all(
        c.object.font_size == 20
        for c in large.lines[0].layout.ruby[0].layout.characters
    )
    assert source.dumps() == original
    assert larger_style.fontsize == 40


@pytest.mark.parametrize("rows", [1, 2])
def test_center_anchor_balances_visible_reading_and_body_extents(rows: int):
    track = main(layout=KaraokeRows(rows=rows, anchor="center"), effects=(),
                 source=lambda s: s.style == "Main" and s.display.start <= 2)
    scene = build_lyric_scene(document(), tracks=(track,))
    more_space = build_lyric_scene(document(), tracks=(replace(track, ruby_gap=46),))
    offsets = [b.placement.position.y - a.placement.position.y
               for a, b in zip(scene.plans, more_space.plans, strict=True)]
    assert offsets == pytest.approx([20, 20] if rows == 1 else [0, 40])


def test_inline_lead_only_affects_its_hosts_equal_margin_placement():
    doc = document()
    track = main(layout=KaraokeRows(rows=2), effects=(),
                 cues={"bars": CuePreset(factory=BarsCue(width=42), gap=0)})
    first, second, *_ = build_lyric_scene(doc, tracks=(track,)).plans
    record = next(r for r in doc.records if isinstance(r, Line))
    record.text = CueMarker("lead", "bars").markup() + record.text
    host, peer, *_ = build_lyric_scene(doc, tracks=(track,)).plans
    assert peer.placement.position == second.placement.position
    assert host.placement.position.x != first.placement.position.x


@pytest.mark.parametrize("ruby_near_guide", [True, False])
def test_independent_guide_clears_only_readings_under_its_footprint(ruby_near_guide):
    doc = document()
    first, *_ = doc.lines
    marker = CueMarker("intro", "bars", placement="independent").markup()
    first.text = marker + (r"{\k50}A|a{\k50}WWWWW" if ruby_near_guide else r"{\k50}WWWWW{\k50}A|a")
    track = main(effects=(), cues={"bars": CuePreset(factory=BarsCue(width=8, height=16), gap=10, line_edge="above")})
    plan = build_lyric_scene(doc, tracks=(track,)).plans[0]
    group, = plan.line.independent
    clearance_edge = plan.line.layout.bounds.top if ruby_near_guide else plan.line.layout.body.bounds.top
    assert group.state.position.y + 16 + 10 == pytest.approx(plan.line.state.position.y + clearance_edge)


def test_preview_interval_preserves_row_handoffs_and_source_ownership():
    doc = document()
    track = main()
    whole = build_lyric_scene(doc, tracks=(track,))
    start = whole.plans[0].placement.display.end
    end = start + 0.25
    preview = build_lyric_scene(doc, tracks=(track,), preview_interval=(start, end))
    expected = [plan for plan in whole.plans
                if plan.placement.display.start < end and start < plan.placement.display.end]
    assert 0 < len(preview.plans) == len(expected) < len(whole.plans)
    assert [plan.placement for plan in preview.plans] == [plan.placement for plan in expected]
    assert [obj.id for obj in preview.objects] == [obj.id for plan in expected for obj in plan.line.objects]
    assert preview.replace_records == whole.replace_records


def test_window_paints_only_selected_rows_and_preserves_brush_order(tmp_path, monkeypatch):
    from kara_templater import (
        BLUE,
        RED,
        Glow,
        KaraokeEffects,
        LyricHighlights,
        SecondaryOutline,
    )

    doc = document()
    doc.records.append(Line(start_time=30000, end_time=33000, style="Main", text=r"{\k300}Far"))
    brushes = []
    painted = []

    def brush(line, target):
        brushes.append((line.id, target.id))
        return None

    prepare = LyricHighlights._prepare_paint

    def record(self, line, widths):
        plan = prepare(self, line, widths)
        def render():
            painted.append(line.id)
            return plan.render()
        return replace(plan, render=render)

    monkeypatch.setattr(LyricHighlights, "_prepare_paint", record)
    track = main(layout=KaraokeRows(), tail=None, effects=(KaraokeEffects(
        highlight="utopia_scanline", entry="tilt_pop", exit="spin_flip",
        base_material=brush, secondary_outline=SecondaryOutline(RED, 3), glow=Glow(BLUE, blur=5),
    ),))
    whole = build_lyric_scene(doc, tracks=(track,))
    expected_brushes = brushes.copy()
    # Eligible built-in rows remain planned until opened; Hook export lowers them directly.
    assert painted == []
    whole.export_continuous(tmp_path / "whole", start=30.25, duration=0.75)
    assert painted == []
    for plan in whole.plans:
        _ = plan.line.children
    assert set(painted) == {plan.line.id for plan in whole.plans}
    painted.clear()
    brushes.clear()
    window = (30.25, 31.0)
    preview = build_lyric_scene(doc, tracks=(track,), preview_interval=window)
    (selected,) = preview.plans
    assert painted == []
    assert brushes == expected_brushes
    assert selected.layout_request == whole.plans[-1].layout_request
    assert selected.placement == whole.plans[-1].placement
    preview.export_continuous(tmp_path / "preview", start=window[0], duration=window[1] - window[0])
    assert painted == []
    assert (tmp_path / "whole").read_bytes() == (tmp_path / "preview").read_bytes()
    _ = selected.line.children
    assert painted == [selected.line.id]


def test_cross_track_shared_region_resolves_padding_overlap_without_warning():
    import warnings

    doc = Document.create(
        width=1280,
        height=720,
        styles=(
            Style(name="SingerA", fontname="DejaVu Sans", fontsize=44, shadow=0),
            Style(name="SingerB", fontname="DejaVu Sans", fontsize=44, shadow=0),
        ),
    )
    doc.records.extend(
        (
            Line(start_time=2000, end_time=4000, style="SingerA", text=r"{\k100}First {\k100}line"),
            Line(start_time=4500, end_time=6500, style="SingerA", text=r"{\k100}Second {\k100}line"),
            Line(start_time=7500, end_time=9500, style="SingerB", text=r"{\k100}Third {\k100}line"),
            Line(start_time=10000, end_time=12000, style="SingerB", text=r"{\k100}Fourth {\k100}line"),
        )
    )
    track_a = Track(
        id="singer_a",
        source=lambda s: s.style == "SingerA",
        preview=1.0,
        effects=(
            LyricRule("line", "enter", FadeIn(), duration=0.3),
            LyricRule("line", "exit", FadeOut(), duration=0.3),
        ),
    )
    track_b = Track(
        id="singer_b",
        source=lambda s: s.style == "SingerB",
        preview=1.5,
        effects=(
            LyricRule("line", "enter", FadeIn(), duration=0.3),
            LyricRule("line", "exit", FadeOut(), duration=0.3),
        ),
    )
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        scene = build_lyric_scene(doc, tracks=(track_a, track_b))
    assert not caught
    a_plans = [p for p in scene.plans if p.track_id == "singer_a"]
    b_plans = [p for p in scene.plans if p.track_id == "singer_b"]
    # Both rows hand off cleanly across tracks without overlapping display windows.
    assert a_plans[0].placement.display.end <= b_plans[0].placement.display.start
    assert a_plans[1].placement.display.end <= b_plans[1].placement.display.start
    assert any("after" in note or "for" in note for p in (*a_plans, *b_plans) for note in p.placement.adjustments)
    # Preview interval matches full-song cross-track handoff placements identically.
    preview = build_lyric_scene(doc, tracks=(track_a, track_b), preview_interval=(6.0, 8.0))
    expected = [p for p in scene.plans if p.placement.display.start < 8.0 and p.placement.display.end > 6.0]
    assert [p.placement for p in preview.plans] == [p.placement for p in expected]


def test_cross_track_required_overlap_emits_warning_while_same_source_views_do_not():
    import warnings

    doc = Document.create(
        width=640,
        height=360,
        styles=(
            Style(name="A", fontname="DejaVu Sans", fontsize=32, shadow=0),
            Style(name="B", fontname="DejaVu Sans", fontsize=32, shadow=0),
        ),
    )
    doc.records.extend(
        (
            Line(start_time=1000, end_time=4000, style="A", text=r"{\k300}Alpha"),
            Line(start_time=2000, end_time=5000, style="B", text=r"{\k300}Beta"),
        )
    )
    shared = Layout(rows=1, position=Vec2(80, 200))
    track_a = Track(id="a", source=lambda s: s.style == "A", layout=shared)
    track_b = Track(id="b", source=lambda s: s.style == "B", layout=shared)
    with pytest.warns(UserWarning, match="Cross-track lyric overlap"):
        build_lyric_scene(doc, tracks=(track_a, track_b))

    # Same-source layered views in the same position remain intentional and quiet.
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        build_lyric_scene(doc, tracks=(track_a, replace(track_a, id="a_shadow")))
    assert not caught

    # Spatially separated tracks singing simultaneously do not warn either.
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        build_lyric_scene(
            doc,
            tracks=(
                track_a,
                replace(track_b, layout=Layout(rows=1, position=Vec2(80, 40))),
            ),
        )
    assert not caught


def test_deferred_catalog_rows_preserve_placement_sources_and_authored_brushes(monkeypatch, tmp_path):
    import os

    from kara_templater import KaraokeEffects

    doc = Document.create(styles=(Style(name="Solo", fontname="DejaVu Sans"),))
    for index in range(18):
        doc.records.append(Line(start_time=2000 * index, end_time=2000 * index + 1000,
                                style="Solo", text=r"{\k50}ALPHA|a{\k50}BETA"))
    calls = []
    def material(line, target):
        calls.append((os.getpid(), line.id, target.id))
        return None

    effect = KaraokeEffects(entry="tilt_pop", exit="spin_flip", material=material)
    track = Track(id="test", effects=(effect,))
    deferred = build_lyric_scene(doc, tracks=(track,))
    author_calls = tuple(calls)
    calls.clear()
    monkeypatch.setattr(KaraokeEffects, "_independent_paint", False)
    serial = build_lyric_scene(doc, tracks=(track,))
    assert tuple(calls) == author_calls
    assert calls and all(pid == os.getpid() for pid, _, _ in calls)
    for first, second in zip(deferred.plans, serial.plans, strict=True):
        assert (first.source, first.layout_request, first.placement) == (second.source, second.layout_request, second.placement)
        assert [target.id for target in first.line.targets] == [target.id for target in second.line.targets]
        assert first.line.layout.lyrics is first.source.lyrics
    # Isolate the row builder comparison from any variation in atlas packing.
    from kara_templater.output.hook import parallel

    monkeypatch.setattr(parallel, "compiler_workers", lambda _: 1)
    for name, scene in (("serial", serial), ("deferred", deferred)):
        scene.export(tmp_path / f"{name}.hook")
    assert (tmp_path / "serial.hook").read_bytes() == (tmp_path / "deferred.hook").read_bytes()


def test_parallel_row_keeps_original_objects_and_new_shared_children():
    import multiprocessing
    import os

    from kara_templater import LyricLine, ObjectGroup
    from kara_templater.lyrics._line_workers import finish_rows, row_references

    if "fork" not in multiprocessing.get_all_start_methods():
        pytest.skip("row workers use fork")
    line = build_lyric_scene(document(), tracks=(main(),)).plans[0].line
    positions = tuple(Vec2(i, -i) for i in range(300))
    refs = (*row_references(line, ()), *positions)

    def finish(_: int) -> LyricLine:
        state = replace(line.state, position=positions[-1], rotation=os.getpid())
        cue = ObjectGroup(id="worker-cue", lifetime=line.lifetime, state=state, children=())
        return replace(line, state=state, independent=(cue, cue))

    result, = finish_rows(finish, (refs,), (0,), 1)
    assert result.state.rotation != os.getpid()
    assert result.layout is line.layout
    assert result.state.position is positions[-1]
    assert result.independent[0] is result.independent[1]
    assert result.independent[0].state is result.state


def test_retained_worker_row_resolves_root_and_external_child_references_on_demand():
    import multiprocessing
    import pickle
    import weakref
    from copy import deepcopy

    from kara_templater import FollowObject, Scene, SceneReferenceError, TextObject
    from kara_templater.lyrics._line_workers import finish_rows, row_references

    if "fork" not in multiprocessing.get_all_start_methods():
        pytest.skip("row workers use fork")
    line = build_lyric_scene(document(), tracks=(main(),)).plans[0].line
    child = line.children[0]
    refs = (row_references(line, ()),)

    def retained():
        row, = finish_rows(lambda _: line, refs, (0,), 1)
        assert "children" not in vars(row)
        return row

    unopened = retained()
    unused = weakref.ref(unopened)
    del unopened
    assert unused() is None

    row = retained()
    follower = TextObject(id="follower", text="f", lifetime=line.lifetime, reference=FollowObject(child.id))
    scene = Scene(Document.create()).add(row, follower)
    eager = Scene(Document.create()).add(line, follower).evaluator()
    evaluator = scene.evaluator()
    t = row.lifetime.start
    assert evaluator.at(row.id, t) == eager.at(row.id, t)
    assert evaluator.referenced(follower.id) and not evaluator.referenced(child.id)
    assert "children" not in vars(row)
    assert evaluator.at(follower.id, t) == eager.at(follower.id, t)
    assert row.children is vars(row)["children"]
    assert row.layout is line.layout

    for clone in (deepcopy, lambda v: pickle.loads(pickle.dumps(v)), lambda v: replace(v, track_index=1)):
        original = retained()
        copy = clone(original)
        assert isinstance(copy.children, tuple) and copy.children == line.children
        assert "_pending_children" not in vars(copy)
    row = retained()
    duplicate = replace(follower, id=child.id, reference=None)
    with pytest.raises(SceneReferenceError, match="duplicate object identity") as error:
        Scene(Document.create()).add(row, duplicate).evaluator()
    assert error.value.object_id == child.id


def test_lyric_selections_use_retained_ancestry_and_follow_edited_aliases():
    import multiprocessing
    import pickle

    from kara_templater import LyricTarget, ObjectGroup, TextObject
    from kara_templater.lyrics._line_workers import finish_rows, row_references

    if "fork" not in multiprocessing.get_all_start_methods():
        pytest.skip("row workers use fork")
    base = build_lyric_scene(document(), tracks=(main(),)).plans[0].line
    glyph = TextObject(id="光", text="光", lifetime=base.lifetime)
    group = ObjectGroup(id="word", children=(glyph,), lifetime=base.lifetime)
    cue = replace(group, id="cue", children=(replace(glyph, id="icon"),))
    targets = (
        LyricTarget(base.id, base.id, "line"), LyricTarget("w", "word", "syllable", aliases=("cue",)),
        LyricTarget("a", "word", "segment"), LyricTarget("b", "word", "segment"),
        LyricTarget("body", "光", "character"), LyricTarget("icon", "icon", "cue_icon", tags=frozenset({"lead"})),
    )
    line = replace(base, children=(group,), independent=(cue,), targets=targets)
    row, = finish_rows(lambda _: line, (row_references(line, ()),), (0,), 1)
    assert "children" not in vars(row)
    assert "targets" not in vars(row) and "fronts" not in vars(row)
    assert row.query("segment") == targets[2:4]
    assert row.targets[0] is targets[0] and row.fronts == line.fronts
    assert row.query("syllable", "character", "cue_icon") == targets[1:2]
    assert row.query(tags=frozenset({"lead"})) == targets[-1:]
    assert row.query("cue_icon", "cue_icon") == targets[-1:]
    assert row.query() == targets[:1]
    assert "children" not in vars(row)
    assert row._target_catalog.query({"targets": [(t.id, t.node_id, t.role) for t in (targets[3], targets[2], targets[3])]}) == [3, 2]

    restored = pickle.loads(pickle.dumps(row))
    assert restored.query("syllable", "character", "cue_icon") == targets[1:2]
    clock = replace(row.lifetime, end=row.lifetime.end + 1)
    retimed = row.with_display(clock)
    assert retimed.query("segment") == targets[2:4]
    assert retimed._target_catalog is row._target_catalog
    without_alias = replace(retimed, targets=(targets[0], replace(targets[1], aliases=()), *targets[2:]))
    assert without_alias.query("syllable", "cue_icon") == (without_alias.targets[1], targets[-1])
    reparented = replace(retimed, children=(replace(group, children=()), glyph))
    assert reparented.query("syllable", "character", "cue_icon") == (targets[1], targets[4])


def test_retimed_shared_glyph_keeps_source_or_trims_its_own_mask():
    from kara_templater import Lifetime, RectangleClip, RectangleKeyframes, TextObject

    base = build_lyric_scene(document(), tracks=(main(),)).plans[0].line
    old = Lifetime(2, 5)
    mask = RectangleKeyframes(((0., (0., 0., 4., 4.)), (1., (0., 0., 3., 4.)),
                               (1., (1., 0., 3., 4.)), (2., (2., 0., 3., 4.))))
    face = TextObject(id="retimed", lifetime=old, text="A", clip=RectangleClip(0, 0, 4, 4, deform=mask))
    fixed = replace(face, id="fixed", lifetime=Lifetime(3, 6))
    row = replace(base, lifetime=old, animations=(), clock_start=None, children=(face, fixed))
    out = row.with_display(Lifetime(1, 3))
    updated, other = out.children
    assert other is fixed and updated.time_origin == 2 and updated.lifetime == out.lifetime
    assert isinstance(updated.clip, RectangleClip) and isinstance(updated.clip.deform, RectangleKeyframes)
    assert updated.clip.deform.keyframes == mask.keyframes[:3]
    assert isinstance(face.clip, RectangleClip) and face.clip.deform is mask and face.clock_start is None
    assert row.with_display(old).children[0].clip is face.clip
    with pytest.raises(ValueError, match="clock origin"):
        row.with_display(Lifetime(0, 1))


def test_retained_hook_snapshot_skips_rows_outside_seek_and_keeps_original_paint(tmp_path):
    import multiprocessing

    from kara_templater import Lifetime, TextObject, VisualState
    from kara_templater.lyrics._line_workers import finish_rows, row_references

    if "fork" not in multiprocessing.get_all_start_methods():
        pytest.skip("row workers use fork")
    base = build_lyric_scene(document(), tracks=(main(),)).plans[0].line
    originals = []
    for i in range(2):
        clock = Lifetime(3 * i, 3 * i + 1)
        glyph = TextObject(id=f"face-{i}", lifetime=clock, text="A", state=VisualState(position=Vec2(20, 20)))
        originals.append(replace(base, id=f"row-{i}", lifetime=clock, clock_start=None, animations=(), children=(glyph,)))
    rows = list(finish_rows(originals.__getitem__, tuple(row_references(r, ()) for r in originals), (0, 1), 1))
    scene = Scene(Document.create()).add(*rows)
    hook = scene.prepare_hook()
    scene.objects.clear()
    assert all("children" not in vars(row) for row in rows)
    serial = Scene(Document.create()).add(*originals).prepare_hook()
    for duration in (1., None):
        hook.export(tmp_path / "retained.hook", duration=duration)
        serial.export(tmp_path / "serial.hook", duration=duration)
        assert (tmp_path / "retained.hook").read_bytes() == (tmp_path / "serial.hook").read_bytes()
        if duration is not None:
            assert "children" in vars(rows[0]) and "children" not in vars(rows[1])


class _UnrestorableChildState:
    def __getstate__(self):
        return {}

    def __setstate__(self, state):
        raise TypeError("host state cannot be restored")


def test_child_with_unrestorable_host_state_replays_complete_row_in_caller():
    import multiprocessing
    import os

    from kara_templater import TextObject
    from kara_templater.lyrics._line_workers import finish_rows, row_references

    if "fork" not in multiprocessing.get_all_start_methods():
        pytest.skip("row workers use fork")
    original = build_lyric_scene(document(), tracks=(main(),)).plans[0].line

    def finish(_):
        glyph = TextObject(id="child", text="A", lifetime=original.lifetime)
        vars(glyph)["host_state"] = _UnrestorableChildState()
        return replace(original, track_index=os.getpid(), children=(glyph,))

    row, = finish_rows(finish, (row_references(original, ()),), (0,), 1)
    assert row.track_index == os.getpid()
    assert isinstance(vars(row.children[0])["host_state"], _UnrestorableChildState)


def test_worker_row_backreference_points_to_returned_row():
    import multiprocessing

    from kara_templater import TextObject
    from kara_templater.lyrics._line_workers import finish_rows, row_references

    if "fork" not in multiprocessing.get_all_start_methods():
        pytest.skip("row workers use fork")
    source = build_lyric_scene(document(), tracks=(main(),)).plans[0].line

    def finish(_):
        child = TextObject(id="child", text="A", lifetime=source.lifetime)
        result = replace(source, children=(child,))
        vars(child)["owner"] = result
        return result

    row, = finish_rows(finish, (row_references(source, ()),), (0,), 1)
    assert vars(row.children[0])["owner"] is row
