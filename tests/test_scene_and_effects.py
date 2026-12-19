"""Behavioral and wire-format contract tests for Scene, Track, WGSL paint & motion."""

import json
import math
import struct
from dataclasses import replace
from pathlib import Path
from typing import Any, Literal, cast, get_args

import pytest

from kara_templater import (
    BarsCue,
    Brush,
    ChapterCue,
    Color,
    CountInClock,
    CueIcon,
    CuePath,
    Document,
    DrawGradient,
    Extrusion,
    FontSource,
    Glow,
    Gradient,
    Group,
    Icon,
    Interval,
    Keyframe,
    LayoutConflict,
    LayoutLineLocation,
    LineRef,
    LyricCue,
    LyricEffect,
    LyricReplacement,
    LyricSegment,
    LyricSource,
    LyricSpan,
    LyricUnit,
    LyricWipe,
    MaterialClip,
    Motion,
    PaintInput,
    ParticlePreset,
    PathDraw,
    PathMorph,
    Rect,
    RowContinuity,
    RowFit,
    ScalePulse,
    Scanline,
    Scene,
    SecondaryOutline,
    ShaderMotion,
    ShaderPaint,
    SignalCue,
    SoloLine,
    SourceFilter,
    SwitchHighlight,
    TextCue,
    TextDraw,
    Track,
    TrackRow,
    TransitionPreset,
    Vec2,
    VectorPath,
    VolumeCue,
    WipeCue,
    WipeHighlight,
    compile_hook,
    em,
    fade_in_out,
    lerp_motion,
    sample_keyframes,
)

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def test_wipe_reverse_actually_changes_compiled_hook():
    doc = Document.load(EXAMPLES / "karaoke.ass")
    fwd = Scene(width=doc.width, height=doc.height).add(
        Track(source=doc, font="sans-serif", highlight=WipeHighlight(color=Color.hex("#ff4488"), reverse=False))
    ).compile_hook()
    rev = Scene(width=doc.width, height=doc.height).add(
        Track(source=doc, font="sans-serif", highlight=WipeHighlight(color=Color.hex("#ff4488"), reverse=True))
    ).compile_hook()
    assert b"//!HOOK MAIN" in fwd and b"//!HOOK MAIN" in rev
    assert fwd != rev


def test_scanline_strength_and_reading_only_affect_compiled_hook():
    doc = Document.load(EXAMPLES / "multi_reading.ass")
    weak = Scene(width=doc.width, height=doc.height).add(
        Track(
            source=doc,
            font="sans-serif",
            highlight=WipeHighlight(
                color=Color.hex("#ff4488"),
                scanline=Scanline(color=Color.hex("#ffffff"), strength=0.15),
            ),
        )
    ).compile_hook()
    strong = Scene(width=doc.width, height=doc.height).add(
        Track(
            source=doc,
            font="sans-serif",
            highlight=WipeHighlight(
                color=Color.hex("#ff4488"),
                scanline=Scanline(color=Color.hex("#ffffff"), strength=0.95),
            ),
        )
    ).compile_hook()
    assert weak != strong


def test_track_ruby_size_actually_changes_layout_and_hook():
    doc = Document.load(EXAMPLES / "multi_reading.ass")
    small = Scene(width=doc.width, height=doc.height).add(
        Track(source=doc, font="sans-serif", size=44.0, ruby_size=12.0)
    ).compile_hook()
    large = Scene(width=doc.width, height=doc.height).add(
        Track(source=doc, font="sans-serif", size=44.0, ruby_size=34.0)
    ).compile_hook()
    assert small != large


def test_scale_pulse_finishes_inside_the_note_without_extending_the_track_tail():
    line = LyricSource("line", 2, 4, "A", (LyricUnit(0, 1, (LyricSegment(2, 4),)),))
    highlight = WipeHighlight(Color.hex("#ff4488"), pulse=ScalePulse(peak=1.1, peak_at=0.35))
    track = Track(source=(line,), tail=0.2, highlight=highlight,
                  transitions=TransitionPreset(exit_duration=0.2))
    scene = Scene().add(track)
    assert scene.measure(track, {"line": LyricSpan("line")})["line"].line.display[1] == pytest.approx(4.2)
    assert scene.compile_hook() != Scene().add(replace(track, highlight=replace(highlight, pulse=None))).compile_hook()
    invalid = replace(highlight, pulse=ScalePulse(peak_at=1.0))
    with pytest.raises(ValueError, match="scale pulse"):
        Scene().add(replace(track, highlight=invalid)).compile_hook()


@pytest.mark.parametrize(("preset", "fixed_size_key"), [(SignalCue, "size"), (WipeCue, "size"), (VolumeCue, "height")])
def test_graphic_cue_size_follows_track_font(preset, fixed_size_key):
    unit = LyricUnit(0, 1, (LyricSegment(3, 4),))
    line = LyricSource("line", 3, 4, "A", (unit,))
    for options, height in [({}, 36), ({"size_ratio": 0.5}, 18), ({"size_ratio": 0.5, fixed_size_key: 12}, 12)]:
        track = Track(source=(line,), size=36, font="sans-serif", cues={"pickup": preset(**options)},
                      line_cues={line.id: (LyricCue("start", "pickup"),)})
        tracks = Scene().add(track).layout().tracks
        cue = tracks[0].lines[0].cues[0]
        assert cue.size.y == height


@pytest.mark.parametrize(("size", "border"), [(16, 0), (66, 3), (100, 12)])
def test_wipe_row_spacing_reserves_painted_icons_and_preserves_authored_pitch(size, border):
    line = _cue_line("line", 3, 4)

    def planned(*, count: int = 3, shape: CueIcon = "circle", spacing: float | None = None):
        preset = WipeCue(count=count, shape=shape, spacing=spacing)
        track = Track(source=(line,), size=size, border=border, font="sans-serif", cues={"pickup": preset},
                      line_cues={line.id: (LyricCue("start", "pickup"),)})
        tracks = Scene().add(track).layout().tracks
        return tracks[0].lines[0].cues[0]

    for shape, ink_width in (("circle", size), ("sparkle", 0.98 * size)):
        cue = planned(shape=shape)
        parts = [part for part in cue.parts if not part.after]
        positions = [part.bounds.left for part in parts]
        pitch = positions[1]
        assert positions == [0, pitch, 2 * pitch]
        assert pitch - ink_width - 2 * cue.border == pytest.approx(size / 8)
        assert cue.size == Vec2(positions[-1] + size, size)
        # Both masks use the same row-wide sweep edge in each icon's local coordinates.
        assert all(part.clip[0].origin.x + x == pytest.approx(parts[0].clip[0].origin.x)
                   for part, x in zip(parts, positions, strict=True))
        assert any(key.extent.x < 0 for part in cue.parts for key in part.clip)

    for spacing in (0, 5):
        assert planned(spacing=spacing).size == Vec2(3 * size + 2 * spacing, size)
    assert planned(count=1).size == Vec2(size, size)
    # The note has enough side bearings even with the widest outline.
    assert planned(shape="note8").size == Vec2(3 * size, size)
    assert planned(shape="petal", spacing=0).size == Vec2(3 * size, size)
    if border:
        assert planned(shape="petal").size.x > 3 * size


def _cue_line(name, start, end):
    return LyricSource(name, start, end, "A", (LyricUnit(0, 1, (LyricSegment(start, end),)),))


def _pickup(*names: str) -> dict[str, tuple[LyricCue, ...]]:
    return {name: (LyricCue("start", "pickup", placement="inline"),) for name in names}


def _cue_rows(track):
    return Scene().add(track).layout().tracks[0].lines


@pytest.mark.parametrize("shape", get_args(CueIcon))
def test_builtin_icon_compiles_standalone_and_in_both_countdowns(shape: CueIcon):
    scene = Scene().add(PathDraw(Icon(shape, size=60), 0, 2))
    for i, preset in enumerate((SignalCue(shape=shape), WipeCue(shape=shape))):
        line = _cue_line(f"line{i}", 3 + 4 * i, 4 + 4 * i)
        scene.add(Track(source=(line,), font="sans-serif", cues={"pickup": preset}, line_cues=_pickup(line.id)))
    assert b"//!HOOK MAIN" in scene.compile_hook()


@pytest.mark.parametrize("name", ["square", "rounded"])
def test_removed_icons_are_rejected(name: str):
    shape = cast(CueIcon, name)
    with pytest.raises(ValueError, match="unknown cue icon"):
        Scene().add(PathDraw(Icon(shape, size=60), 0, 2)).compile_hook()
    for preset in (SignalCue(shape=shape), WipeCue(shape=shape)):
        track = Track(source=(_cue_line("line", 3, 4),), font="sans-serif",
                      cues={"pickup": preset}, line_cues=_pickup("line"))
        with pytest.raises(ValueError, match="unknown (lamp shape|cue icon)"):
            Scene().add(track).compile_hook()


def test_track_count_in_addresses_a_line_without_altering_the_source():
    pickup = LyricCue("handheld", "pickup", placement="inline")
    first = replace(_cue_line("first", 4, 5), chapter="verse")
    second = replace(_cue_line("second", 9, 10), chapter="bridge")
    track = Track((first, second), bpm=120, chapter_cue=ChapterCue(CountInClock()),
                  cues={"pickup": BarsCue(steps=2, step_duration_hint=0.5)},
                  line_cues={"second": (pickup,)})
    intro, bridge = _cue_rows(track)
    assert [cue.id for cue in intro.count_ins] == ["chapter"]
    assert [cue.id for cue in bridge.count_ins] == ["chapter", "handheld"]
    assert bridge.count_ins[0].boundaries == (5, 6, 7, 8)
    assert bridge.count_ins[1].steps == ((8, 8.5), (8.5, 9))
    assert bridge.timing == (9, 10)
    assert not _cue_rows(Track((first, second)))[1].count_ins
    with pytest.raises(ValueError, match="unknown count-in line: absent"):
        _cue_rows(replace(track, line_cues={"absent": (pickup,)}))
    with pytest.raises(ValueError, match="cue handheld: unknown preset"):
        _cue_rows(replace(track, cues=None))
    with pytest.raises(ValueError, match="offset outside the lyric body"):
        _cue_rows(replace(track, line_cues={"second": (replace(pickup, offset=2),)}))
    with pytest.raises(ValueError, match="duplicate cue identity handheld"):
        _cue_rows(replace(track, line_cues={"second": (pickup, pickup)}))


@pytest.mark.parametrize(("options", "lamp_end_times"), [
    ({}, [2, 3, 4]),
    ({"direction": "left_to_right"}, [2, 3, 4]),
    ({"direction": "right_to_left"}, [4, 3, 2]),
])
def test_signal_cue_extinguishes_lamps_in_the_configured_order(options, lamp_end_times):
    track = Track(source=(_cue_line("line", 4, 5),), font="sans-serif",
                  cues={"pickup": SignalCue(edge_brightness=0, **options)}, line_cues=_pickup("line"))
    cue = _cue_rows(track)[0].cues[0]
    lamps = sorted(cue.parts, key=lambda part: part.bounds.left)
    assert [lamp.lifetime[1] for lamp in lamps] == lamp_end_times


@pytest.mark.parametrize("factory", [SignalCue, TextCue, BarsCue, VolumeCue, WipeCue])
def test_countdown_waits_with_the_row_then_finishes_on_the_first_note(factory):
    preset = factory(steps=4, step_duration_hint=0.3)
    track = Track(source=(_cue_line("line", 6, 7),), font="sans-serif",
                  bpm=120, preview=3, cues={"pickup": preset}, line_cues=_pickup("line"))
    row = _cue_rows(track)[0]
    cue = row.cues[0]
    assert cue.lifetime == (row.display[0], 6)
    assert cue.lifetime[0] == 3
    assert cue.countdown_start == 5
    assert min(p.lifetime[0] for p in cue.parts) == 3
    assert max(p.lifetime[1] for p in cue.parts) == 6
    if factory is TextCue:
        assert [p.name for p in cue.parts] == ["4", "3", "2", "1"]
        assert [p.lifetime[1] for p in cue.parts] == [5.25, 5.5, 5.75, 6]
    if factory is WipeCue:
        assert len(cue.parts) == 8
        assert all(p.clip[0].time == 2 for p in cue.parts)
    if factory is VolumeCue:
        assert cue.flash_count == 2 * (4 - 1)
    assert b"//!HOOK MAIN" in Scene(width=1280, height=720).add(track).compile_hook()


@pytest.mark.parametrize("offset", [-0.125, 0.1])
def test_countdown_offset_shifts_its_clock_and_preserves_lyric_timing(offset):
    track = Track(source=(_cue_line("line", 4, 5),), font="sans-serif", bpm=120,
                  cues={"pickup": WipeCue(steps=4, step_duration_hint=.5, end_offset=offset)},
                  line_cues=_pickup("line"))
    row = _cue_rows(track)[0]
    cue, = row.cues
    assert row.timing == (4, 5)
    assert cue.lifetime[1] == pytest.approx(4 + offset)
    assert cue.countdown_start == pytest.approx(2 + offset)


@pytest.mark.parametrize(("bpm", "hint", "expected"),
                         [(None, 0.31, 0.31), (120, 0.375, 0.25), (120, 0.032, 0.03125),
                          (120, 1.7, 2), (140, 0.5, 60 / 140)])
def test_step_duration_is_exact_or_the_nearest_dyadic_beat(bpm, hint, expected):
    track = Track(source=(_cue_line("line", 8, 9),), font="sans-serif", bpm=bpm,
                  cues={"pickup": BarsCue(steps=3, step_duration_hint=hint)}, line_cues=_pickup("line"))
    assert _cue_rows(track)[0].cues[0].countdown_start == pytest.approx(8 - 3 * expected)


def test_short_gap_omits_whole_countdown_and_its_inline_space():
    from dataclasses import replace

    track = Track(source=(_cue_line("early", 0.25, 1), _cue_line("short", 2, 3), _cue_line("fits", 6, 7)),
                  font="sans-serif", cues={"pickup": TextCue()}, line_cues=_pickup("early", "short", "fits"))
    early, short, fits = _cue_rows(track)
    clean = replace(track, line_cues=None)
    for row, unmarked in zip((early, short), _cue_rows(clean)[:2], strict=True):
        assert not row.cues
        assert row.bounds == unmarked.bounds
    assert fits.cues[0].countdown_start == 3


def test_chapter_count_in_uses_typed_preset_and_yields_to_line_cue_when_short():
    from dataclasses import replace

    source = (
        replace(_cue_line("first", 4, 5), chapter="verse"),
        replace(_cue_line("second", 7, 8), chapter="verse"),
        replace(_cue_line("manual", 12, 13), chapter="bridge"),
        replace(_cue_line("short", 14, 15), chapter="outro"),
    )
    preset = WipeCue(steps=3, step_duration_hint=1, after=Color.hex("#D97070"))
    track = Track(source=source, cues={"pickup": preset}, chapter_cue=ChapterCue(preset),
                  line_cues=_pickup("manual"))
    first, second, manual, short = _cue_rows(track)
    cue, = first.cues
    assert (cue.id, cue.inline, cue.countdown_start, cue.lifetime[1]) == ("chapter", True, 1, 4)
    assert cue.after == Color.hex("#D97070")
    assert manual.cues[0].id == "start"
    assert not second.cues and not short.cues
    spans = {line.id: LyricSpan(line.id) for line in source}
    measured = Scene().add(track).measure(track, spans)
    first_clock, = measured["first"].line.count_ins
    manual_clock, = measured["manual"].line.count_ins
    assert first_clock.id == "chapter" and first_clock.boundaries == (1, 2, 3, 4)
    assert manual_clock.id == "start" and manual_clock.boundaries == (9, 10, 11, 12)
    assert not measured["short"].line.count_ins
    together = replace(track, chapter_cue=ChapterCue(preset, start_with_cue=True))
    displayed = Scene().add(together).measure(together, spans)
    assert displayed["first"].line.display[0] == first_clock.boundaries[0]
    assert displayed["manual"].line.display == measured["manual"].line.display
    chapter_only = replace(track, source=(source[0],), cues=None, line_cues=None)
    assert b"//!HOOK MAIN" in Scene().add(chapter_only).compile_hook()


def test_count_in_clocks_supply_custom_effect_timing_without_changing_lyric_layout():
    first = replace(_cue_line("first", 4, 6), chapter="verse")
    second = replace(_cue_line("second", 9, 11), chapter="chorus")
    track = Track(source=(first, second), bpm=120)
    rule = ChapterCue(CountInClock(steps=3, step_duration_hint=.45), chapters=("verse",))
    timed = replace(track, chapter_cue=rule)
    scene = Scene().add(timed)
    first_measure = scene.measure(timed, {"first": LyricSpan("first")})["first"]
    assert first_measure.line.id == "first" and first_measure.line.chapter == "verse"
    assert first_measure.line.timing == (4, 6)
    assert first_measure.line.bounds.left <= first_measure.bounds.left
    clock, = first_measure.line.count_ins
    assert clock.id == "chapter"
    assert clock.steps == ((2.5, 3), (3, 3.5), (3.5, 4))
    assert not scene.measure(timed, {"second": LyricSpan("second")})["second"].line.count_ins
    assert scene.compile_hook() == Scene().add(track).compile_hook()
    with pytest.raises(ValueError, match="unknown count-in chapter: break"):
        _cue_rows(replace(timed, chapter_cue=replace(rule, chapters=("break",))))
    with pytest.raises(ValueError, match="timing-only count-in has no inline placement"):
        _cue_rows(replace(timed, chapter_cue=replace(rule, placement="inline")))


@pytest.mark.parametrize(("with_chapter", "preview", "display_start"), [
    (False, .4, 9), (False, 3, 7), (True, .4, 7.5),
])
def test_chapter_cue_hands_off_to_inline_cue_without_changing_singing(with_chapter, preview, display_start):
    rule = ChapterCue(BarsCue(steps=3, step_duration_hint=.5, line_edge="above"),
                      placement="independent", start_with_cue=with_chapter)
    track = Track((_cue_line("line", 10, 11),), preview=preview, chapter_cue=rule,
                  transitions=TransitionPreset(enter="fade", enter_duration=.4),
                  cues={"pickup": WipeCue(steps=2, step_duration_hint=.5)},
                  line_cues=_pickup("line"))
    row, = _cue_rows(track)
    chapter, inline = row.cues
    assert row.display[0] == display_start
    assert row.timing == (10, 11)
    assert chapter.lifetime == (7.5, 9)
    assert inline.lifetime == (9, 10)
    assert row.count_ins[0].boundaries == (7.5, 8, 8.5, 9)
    assert row.count_ins[1].boundaries == (9, 9.5, 10)


def test_measure_can_include_the_advance_of_an_untimed_separator():
    from kara_templater import _core
    from kara_templater.compiler import _pack_scene_json

    source = LyricSource("line", 4, 6, "A\u3000B", (
        LyricUnit(0, 1, (LyricSegment(4, 5),)),
        LyricUnit(1, 2, (LyricSegment(5, 5),)),
        LyricUnit(2, 3, (LyricSegment(5, 6),)),
    ))
    track = Track(source=(source,), font="DejaVu Sans")
    scene = Scene().add(track)
    spans = {"line": LyricSpan("line")}
    ordinary = scene.measure(track, spans)["line"]
    measured = scene.measure(track, spans, include_spacing=True)["line"]
    assert [cell.text for cell in ordinary.body] == ["A", "B"]
    assert [cell.text for cell in measured.body] == ["A", "\u3000", "B"]
    assert measured.body[1].timing == (5, 5)
    assert measured.body[1].bounds.width > 0
    assert measured.body[1].ink is None
    assert ordinary.line == measured.line
    assert ordinary.body_ink_bounds() == measured.body_ink_bounds()
    request = {
        "type": "measure",
        "track": [0],
        "spans": {"line": {"span": spans["line"].to_portable(), "include_spacing": True}},
    }
    with pytest.raises(ValueError, match="unknown field `include_spacing`"):
        _core.layout_scene(_pack_scene_json(scene.to_portable()), request=json.dumps(request).encode())


def test_measure_reports_glyph_crossings_from_the_selected_wipe():
    line = LyricSource("word", 3, 6, "ABC", (LyricUnit(0, 3, (LyricSegment(3, 6),)),))
    track = Track((line,), font="DejaVu Sans Mono", highlight=WipeHighlight(Color.hex("f90")))
    span = LyricSpan("word")
    local = replace(track, wipes=(LyricWipe(span, 4, 7, Color.hex("0fa")),))
    scene = Scene().add(local)
    original = scene.measure(local, {"word": span}, sweep="outline")["word"].body
    overridden = scene.measure(local, {"word": span}, sweep="fill")["word"].body
    for before, after in zip(original, overridden, strict=True):
        baseline, = before.sweeps
        changed, = after.sweeps
        assert baseline.enter < baseline.center < baseline.complete
        assert (changed.enter, changed.center, changed.complete) == pytest.approx(
            (baseline.enter + 1, baseline.center + 1, baseline.complete + 1)
        )
    assert original[0].sweeps[0].enter == 3
    assert original[-1].sweeps[0].complete == 6


@pytest.mark.parametrize("options", [{"steps": 0}, {"steps": -1}, {"steps": 1.5},
                                      {"stepDurationHint": 0}, {"duration": 1}, {"lead": 1}])
def test_invalid_countdown_configuration_raises(options):
    track = Track(source=(_cue_line("line", 4, 5),), font="sans-serif",
                  cues={"pickup": SignalCue()}, line_cues=_pickup("line"))
    scene = Scene().add(track).to_portable()
    draws = cast(list[dict[str, Any]], scene["draws"])
    draws[0]["track"]["layout"]["track"]["cues"]["pickup"].update(options)
    with pytest.raises(ValueError):
        compile_hook(scene)


def test_text_and_path_draw_gradients_compile_and_differ_from_solid():
    grad = DrawGradient(
        fill=((0.0, Color.hex("#ff0000")), (60.0, Color.hex("#0000ff"))),
        outline=((0.0, Color.hex("#ffff00")), (60.0, Color.hex("#00ff00"))),
        axis="vertical",
        space="local",
    )
    solid_text = Scene(width=640, height=360, start=0.0, end=2.0).add(
        TextDraw(text="GRAD", start=0.0, end=2.0, position=Vec2(320.0, 180.0), font="sans-serif",
                 brush=Brush(color=Color.hex("#ffffff"), border=2.0))
    ).compile_hook()
    grad_text = Scene(width=640, height=360, start=0.0, end=2.0).add(
        TextDraw(text="GRAD", start=0.0, end=2.0, position=Vec2(320.0, 180.0), font="sans-serif",
                 brush=Brush(color=Color.hex("#ffffff"), border=2.0), gradient=grad)
    ).compile_hook()
    assert b"//!HOOK MAIN" in grad_text
    assert grad_text != solid_text

    grad_path = Scene(width=640, height=360, start=0.0, end=2.0).add(
        PathDraw(shape=VectorPath.star(5, 40.0, 16.0), start=0.0, end=2.0, position=Vec2(320.0, 180.0),
                 brush=Brush(color=Color.hex("#ffffff"), border=2.0), gradient=grad)
    ).compile_hook()
    assert b"//!HOOK MAIN" in grad_path


def test_dry_ink_reuses_the_shader_and_rejects_invalid_parameters():
    scene = Scene()
    for bad in (0, -1, math.nan, math.inf):
        with pytest.raises(ValueError, match="scale"):
            scene.dry_ink(scale=bad)
    for bad in (-0.1, 1.1, math.nan):
        with pytest.raises(ValueError, match="strength"):
            scene.dry_ink(strength=bad)
    with pytest.raises(ValueError, match="seed"):
        scene.dry_ink(seed=True)
    assert "materials" not in scene.to_portable()

    ink = scene.dry_ink()
    light = scene.dry_ink(scale=1.5, strength=0.4, seed=3)
    assert light == scene.dry_ink(scale=1.5, strength=0.4, seed=3)
    assert light.program == ink.program
    assert light.target == ink.target == "fill"
    assert light.arguments[:2] == (1.5, 0.4)
    assert light.arguments[2] != ink.arguments[2]
    with pytest.raises(ValueError, match="conflicting material"):
        scene.register_material(ShaderPaint(ink.program, ""))


def test_radial_flare_shares_one_program_across_draws():
    scene = Scene(width=600, height=240)
    gold = scene.radial_flare()
    blue = scene.radial_flare(center=Vec2(160, 80), radius=120, duration=0.8,
                              color=Color(0, 120, 255), flash=Color(160, 230, 255))
    assert gold.arguments[:2] == ((300, 120), 200)
    assert blue.arguments == ((160, 80), 120, Color(0, 120, 255), Color(160, 230, 255))
    assert gold.program == blue.program
    assert gold.target == blue.target == "all"
    scene.add(
        TextDraw("A", 0, 2, position=Vec2(300, 120), materials=(gold,)),
        PathDraw(VectorPath.rectangle(50, 20), 0, 2, position=Vec2(160, 80), materials=(blue,)),
    )
    assert b"//!HOOK MAIN" in scene.compile_hook()
    with pytest.raises(ValueError, match="conflicting material"):
        scene.register_material(ShaderPaint(gold.program, ""))


def test_radial_flare_rejects_invalid_parameters():
    scene = Scene()
    for bad in (0, -1, math.nan, math.inf):
        with pytest.raises(ValueError, match="radius"):
            scene.radial_flare(radius=bad)
        with pytest.raises(ValueError, match="duration"):
            scene.radial_flare(duration=bad)
    with pytest.raises(ValueError, match="opaque"):
        scene.radial_flare(flash=Color(255, 255, 255, 100))
    assert "materials" not in scene.to_portable()


def test_wgsl_shader_paint_with_arguments_paint_input_and_end_duration(tmp_path: Path):
    wgsl = """
fn shade(base: vec4<f32>, ctx: KaraPaintContext, tint: vec3<f32>, boost: f32) -> vec4<f32> {
    let rgb = mix(base.rgb, tint, ctx.progress * boost);
    return vec4<f32>(rgb, base.a);
}
"""
    def build_scene(clip_end: float) -> Scene:
        sc = Scene(width=640, height=360, start=0.0, end=2.0)
        sc.register_material(ShaderPaint(name="tint_boost", wgsl=wgsl))
        sc.add(
            TextDraw(
                text="PAINT",
                start=0.0,
                end=2.0,
                position=Vec2(320.0, 180.0),
                font="sans-serif",
                materials=(
                    MaterialClip(
                        program="tint_boost",
                        start=0.0,
                        end=clip_end,
                        arguments=(PaintInput("tint", Color.hex("#38bdf8")), 0.75),
                    ),
                ),
            )
        )
        return sc

    h_short = build_scene(0.5).compile_hook()
    h_long = build_scene(2.0).compile_hook()
    assert b"//!HOOK MAIN" in h_short and b"//!HOOK MAIN" in h_long
    assert h_short != h_long

    res_dir = build_scene(2.0).export_resources(tmp_path / "paint_res")
    meta = json.loads((res_dir / "textures.json").read_text(encoding="ascii"))
    assert "tint" in meta.get("parameters", {})
    assert (res_dir / "scene.vk.frag").is_file()


def test_wgsl_shader_motion_compiles_and_validates_arity():
    wgsl = """
fn offset(p: f32, amp: f32) -> vec2<f32> {
    return vec2<f32>(cos(p * 6.2831853) * amp, sin(p * 6.2831853) * amp);
}
"""
    sc = Scene(width=640, height=360, start=0.0, end=2.0)
    sc.register_motion(ShaderMotion(name="orbit", wgsl=wgsl, arity=1))
    sc.add(
        TextDraw(
            text="ORBIT",
            start=0.0,
            end=2.0,
            position=Vec2(320.0, 180.0),
            font="sans-serif",
            motion=Motion.shader("orbit", parameters=(24.0,)),
        )
    )
    hook = sc.compile_hook()
    assert b"//!HOOK MAIN" in hook
    assert b"kara_compile_offset" in hook

    bad = Scene(width=640, height=360, start=0.0, end=2.0)
    bad.register_motion(ShaderMotion(name="orbit", wgsl=wgsl, arity=1))
    bad.add(
        TextDraw(
            text="BAD",
            start=0.0,
            end=2.0,
            position=Vec2(320.0, 180.0),
            font="sans-serif",
            motion=Motion.shader("orbit", parameters=(24.0, 10.0)),
        )
    )
    with pytest.raises(ValueError):
        bad.compile_hook()


def test_all_named_easings_and_custom_knot_curve_compile():
    for easing in ("linear", "smooth", "smoother", "ease_in", "ease_out", "ease_in_out", "jump"):
        sc = Scene(width=640, height=360, start=0.0, end=1.0).add(
            TextDraw(
                text="E",
                start=0.0,
                end=1.0,
                position=Vec2(100.0, 100.0),
                font="sans-serif",
                motion=lerp_motion(0.0, 1.0, from_pos=(100.0, 100.0), to_pos=(300.0, 100.0), easing=easing),
            )
        )
        assert b"//!HOOK MAIN" in sc.compile_hook()

    custom = Scene(width=640, height=360, start=0.0, end=1.0).add(
        TextDraw(
            text="C",
            start=0.0,
            end=1.0,
            position=Vec2(100.0, 100.0),
            font="sans-serif",
            motion=lerp_motion(
                0.0,
                1.0,
                from_pos=(100.0, 100.0),
                to_pos=(300.0, 100.0),
                easing=((0.0, 0.0), (0.3, 0.8), (1.0, 1.0)),
            ),
        )
    )
    assert b"//!HOOK MAIN" in custom.compile_hook()


def test_full_track_stack_vertical_extrusion_and_prepared_scene(tmp_path: Path):
    doc = Document.load(EXAMPLES / "karaoke.ass")
    track = Track(
        source=doc,
        font="sans-serif",
        size=48.0,
        border=2.5,
        highlight=WipeHighlight(
            color=Color.hex("#ff4488"),
            feather=em(0.2),
            angle=12.0,
            pulse="utopia",
            scanline=Scanline(color=Color.hex("#ffffff"), width=em(0.15), softness=em(0.08), strength=0.8),
        ),
        glow=Glow(color=Color.hex("#ff4488"), border=4.0, blur=8.0, opacity=0.7),
        secondary_outline=SecondaryOutline(width=3.0, color=Color.hex("#220033")),
        gradient=Gradient(stops=((0.0, Color.hex("#ffffff")), (1.0, Color.hex("#cceeff")))),
        transitions=TransitionPreset(
            enter="char_fade",
            exit="spin_flip",
            enter_duration=0.2,
            exit_duration=0.25,
            enter_unit="character",
            exit_unit="character",
            seed=7,
        ),
    )
    wave = sample_keyframes(
        lambda t: Keyframe(time=t, y=math.sin(t * math.pi) * 6.0),
        start=0.0,
        end=2.0,
        fps=30.0,
    )
    title = TextDraw(
        text="3D",
        start=0.0,
        end=2.0,
        position=Vec2(200.0, 200.0),
        font="sans-serif",
        brush=Brush(
            color=Color.hex("#fde047"),
            border=2.0,
            extrusion=Extrusion(offset=Vec2(4.0, 4.0), color=Color.hex("#92400e")),
        ),
        motion=wave,
    )
    grp = Group(
        draws=(
            PathDraw(
                shape=VectorPath.circle(16.0),
                start=0.0,
                end=2.0,
                position=Vec2(100.0, 100.0),
                brush=Brush(color=Color.hex("#22c55e")),
            ),
        ),
        motion=fade_in_out(0.0, 2.0, fade_in=0.2, fade_out=0.2),
    )
    scene = Scene(width=doc.width, height=doc.height).add(track, title, grp)
    with scene.prepare() as prepared:
        w1 = prepared.export_hook(start=0.0, end=2.0)
        w2 = prepared.export_hook(start=2.0, end=4.0)
        assert b"//!HOOK MAIN" in w1 and b"//!HOOK MAIN" in w2
        res_dir = prepared.export_resources(tmp_path / "res", start=0.0, end=2.0)
        assert (res_dir / "scene.frag").is_file()
        assert (res_dir / "KARAMASK.bin").is_file()
        assert (res_dir / "KARADATA.bin").is_file()

    horiz = compile_hook(Scene(width=doc.width, height=doc.height).add(Track(source=doc, font="sans-serif", vertical=False)))
    vert = compile_hook(Scene(width=doc.width, height=doc.height).add(Track(source=doc, font="sans-serif", vertical=True)))
    assert horiz != vert

    doc_r = Document.load(EXAMPLES / "multi_reading.ass")
    layout = Scene(width=doc_r.width, height=doc_r.height).add(
        Track(source=doc_r, font="sans-serif", highlight=SwitchHighlight(color=Color.hex("#38bdf8"))),
    ).layout()
    assert len(layout.tracks[0].lines) >= 1


@pytest.mark.parametrize(("width", "expected"), [(1920, 2048), (2200, 4096), (4500, 8192)])
def test_hook_and_preview_share_mask_dimensions_and_pixels(tmp_path: Path, width: int, expected: int):
    from kara_templater import VariableBlur

    blur = VariableBlur(((0, 0), (0.5, 8)), max_blur=8, axis="uniform")
    scene = Scene(width=640, height=360).add(PathDraw(
        VectorPath.rectangle(width, 30), 0, 1, Vec2(320, 180), brush=Brush(variable_blur=blur),
    ))
    with scene.prepare() as prepared:
        hook = prepared.export_hook(start=0, end=1)
        out = prepared.export_resources(tmp_path / "res", start=0, end=1)
    metadata = json.loads((out / "textures.json").read_text())
    assert metadata["KARAMASK"][0] == expected
    assert metadata["KARADATA"][0] == 2048
    for name, stride in (("KARAMASK", 1), ("KARADATA", 16)):
        w, h = metadata[name]
        texture = (out / f"{name}.bin").read_bytes()
        assert len(texture) == w * h * stride
        header = f"//!TEXTURE {name}\n//!SIZE {w} {h}\n".encode()
        assert header in hook
        assert hook.split(header, 1)[1].split(b"\n", 3)[2] == texture.hex().encode()


def test_max_bytes_budget_enforced(tmp_path: Path):
    doc = Document.load(EXAMPLES / "karaoke.ass")
    scene = Scene(width=doc.width, height=doc.height).add(Track(source=doc, font="sans-serif"))
    with pytest.raises(ValueError):
        scene.compile_hook(max_bytes=64)
    path = tmp_path / "lyrics.hook"
    expected = scene.compile_hook()
    assert scene.export(path) == path
    assert path.read_bytes() == expected
    with pytest.raises(ValueError, match="Hook byte budget exceeded"):
        scene.export(path, max_bytes=64)
    assert path.read_bytes() == expected


def test_high_rendering_cost_warns_without_blocking_export(tmp_path: Path):
    scene = Scene(width=64, height=64)
    draw = PathDraw(VectorPath.rectangle(64, 64), 1.0, 2.0, position=Vec2(32, 32))
    scene.add(*(draw for _ in range(1025)))
    with pytest.warns(RuntimeWarning, match=r"frame work peaks at 1\.000s.*Tile 0 peaks at 1\.000s"):
        hook = scene.compile_hook()
    assert b"//!HOOK MAIN" in hook

    with scene.prepare() as prepared:
        with pytest.warns(RuntimeWarning, match="Hook rendering may be slow"):
            dest = prepared.export_resources(tmp_path / "costly", start=1.0, end=2.0)
        assert (dest / "scene.frag").is_file()
        prepared.export_hook(start=0.0, end=1.0)


def test_path_morph_resource_cost_and_contour_validation(tmp_path: Path):
    circle = VectorPath.circle(60)
    square = VectorPath.rectangle(90, 90)
    sizes = []
    for duration, fps in ((1, 24), (120, 120)):
        # A registered path can also use the inline path naming prefix.
        scene = Scene(width=320, height=180, fps=fps).register_path("__path_0", square)
        scene.add(PathMorph(circle, "__path_0", 0, duration, position=Vec2(160, 90)))
        with scene.prepare() as prepared:
            out = prepared.export_resources(tmp_path / str(fps), start=0, end=duration)
        metadata = json.loads((out / "textures.json").read_text())
        assert metadata["KARAMASK"] == [2048, 1]
        assert not any((out / "KARAMASK.bin").read_bytes())
        sizes.append(metadata["KARADATA"])
    assert sizes[0] == sizes[1]

    for target, reason in (
        (VectorPath.polygon([(0, 0), (1, 0)], closed=False), "closed contours"),
        ("missing", "unknown path in PathMorph"),
    ):
        with pytest.raises(ValueError, match=reason):
            Scene().add(PathMorph(circle, target, 0, 1)).compile_hook()


def test_font_outline_morph_handles_different_contour_counts():
    face = FontSource.load(Path(__file__).parent / "fonts" / "DejaVuSans.ttf")
    first = VectorPath.from_text("I", face, size=80)
    last = VectorPath.from_text("B", face, size=80)
    assert len(first.contours) == 1 and len(last.contours) == 3
    assert any(len(s) == 6 for c in last.contours for s in c.segments)
    assert b"//!HOOK MAIN" in Scene().add(PathMorph(first, last, 0, 1)).compile_hook()


def test_section_row_morphs_use_one_window_and_keep_boundary_transitions():
    def lyric(name: str, start: float, end: float, chapter: str) -> LyricSource:
        unit = LyricUnit(0, 1, (LyricSegment(start, end, "a"),))
        return LyricSource(name, start, end, "A", (unit,), chapter=chapter)

    sources = (
        lyric("a", 2, 3, "verse"), lyric("b", 3, 4, "verse"),
        lyric("c", 4, 5, "verse"), lyric("d", 5, 6, "verse"),
        lyric("e", 7, 8, "verse"), lyric("solo", 10.5, 11.5, "bridge"),
        lyric("after-rest", 20, 21, "outro"),
    )
    preset = TransitionPreset(enter="fade", exit="fade", enter_duration=1, exit_duration=1, morph=0.35)
    scene = Scene().add(Track(source=sources, rows=2, tail=0, preview=0, transitions=preset))
    layout = scene.layout().tracks[0]
    pairs = {(m.source, m.target): m.window for m in layout.morphs}
    assert set(pairs) == {("a", "c"), ("b", "d"), ("c", "e")}
    rows = {line.id: line for line in layout.lines}
    for (first, following), (start, end) in pairs.items():
        assert rows[first].display[1] == start
        assert rows[following].display[0] == end
        assert end - start == pytest.approx(0.35)
        assert end == rows[following].timing[0]
    assert rows["a"].display[0] <= 1
    assert rows["d"].display[1] >= 7
    assert rows["solo"].display == pytest.approx([9.5, 12.5])


@pytest.mark.parametrize("room", [0.0, 0.125, 1.0])
def test_row_morph_protects_singing_before_preview(room: float):
    def lyric(name: str, start: float, end: float) -> LyricSource:
        return LyricSource(name, start, end, "A", (LyricUnit(0, 1, (LyricSegment(start, end),)),))

    track = Track(
        source=(lyric("a", 2, 3), lyric("b", 3 + room, 5)),
        rows=1, preview=5, transitions=TransitionPreset(morph=0.35),
    )
    scene = Scene().add(track)
    layout = scene.layout().tracks[0]
    assert layout.morphs[0].window == pytest.approx([3, 3 + min(0.35, room)])
    with scene.prepare() as prepared:
        assert prepared.export_hook(start=2.8, end=3.5)


def test_phrase_selection_reports_ambiguous_missing_and_partial_readings():
    from dataclasses import replace

    from kara_templater import LyricEffect, LyricSpan

    line = LyricSource(
        "verse",
        1,
        3,
        "ABAB",
        (
            LyricUnit(0, 2, (LyricSegment(1, 2, "xy"),)),
            LyricUnit(2, 4, (LyricSegment(2, 3, "zz"),)),
        ),
    )
    track = Track(source=(line,), font="DejaVu Sans")

    def measure(effect):
        return Scene().add(replace(track, effects=(effect,))).layout()

    effect = LyricEffect(LyricSpan.text("verse", "AB"), material=MaterialClip("tint"))
    with pytest.raises(ValueError, match="ambiguous"):
        measure(effect)
    for span, message in [
        (LyricSpan.text("verse", "Z"), "not found"),
        (LyricSpan.text("verse", "AB", occurrence=3), "not found"),
        (LyricSpan.text("absent", "AB"), "unknown.*line"),
        (LyricSpan.text("verse", "A", occurrence=2), "shared reading"),
    ]:
        with pytest.raises(ValueError, match=message):
            measure(replace(effect, span=span))
    assert (
        measure(replace(effect, span=LyricSpan.text("verse", "AB", occurrence=2)))
        == Scene().add(track).layout()
    )


def test_phrase_selects_whole_shaped_clusters_across_untimed_spaces():
    from kara_templater import LyricEffect, LyricSpan

    line = LyricSource(
        "verse",
        1,
        3,
        "A\u0301 B",
        (
            LyricUnit(0, 2, (LyricSegment(1, 2),)),
            LyricUnit(2, 3, (LyricSegment(2, 2),)),
            LyricUnit(3, 4, (LyricSegment(2, 3),)),
        ),
    )

    def measure(phrase):
        effect = LyricEffect(
            LyricSpan.text(line.id, phrase),
            motion=Motion((Keyframe(0), Keyframe(1, x=5))),
        )
        return (
            Scene()
            .add(Track(source=(line,), font="DejaVu Sans", effects=(effect,)))
            .layout()
        )

    with pytest.raises(ValueError, match="splits a shaped cluster"):
        measure("A")
    assert (
        measure(line.text)
        == Scene().add(Track(source=(line,), font="DejaVu Sans")).layout()
    )


@pytest.mark.parametrize("skew", [0.0, -0.36])
def test_rotating_lyric_fragments_and_zoom_stay_in_the_lyric_tiles(skew: float):
    from kara_templater import LyricEffect, LyricFragment, LyricSpan

    text = "ABCDEFGH"
    source = LyricSource(
        "row", 146.0032, 147.1353, text,
        (LyricUnit(0, len(text), (LyricSegment(146.0032, 146.7108),
                                LyricSegment(146.7108, 147.1353))),),
    )
    fragments = tuple(
        LyricFragment(
            MaterialClip("strip", target="all", arguments=(float(i),)),
            Motion((Keyframe(0), Keyframe(1, x=5 * i, rotation=8 * i, opacity=0))),
        )
        for i in range(6)
    )
    effect = LyricEffect(
        LyricSpan.text("row", text), clock="span", fragments=fragments,
        motion=Motion((Keyframe(0, skew_x=skew), Keyframe(0.3, y=-10), Keyframe(0.4))),
    )
    scene = Scene().add(Track(
        source=(source,), size=90, effects=(effect,),
        highlight=WipeHighlight(Color.hex("#85cff0"), pulse="zoom"),
    ))
    scene.register_material(
        ShaderPaint(
            "strip",
            """
        fn shade(v: vec4<f32>, ctx: KaraPaintContext, n: f32) -> vec4<f32> {
            let strip = clamp(floor(ctx.local.x / 15.0), 0.0, 5.0);
            return vec4<f32>(v.rgb, select(0.0, v.a, strip == n));
        }
    """,
        )
    )
    data = bytes.fromhex(
        scene.compile_hook().split(b"//!TEXTURE KARADATA\n", 1)[1].splitlines()[3].decode()
    )
    columns, directory = (int(struct.unpack_from("<f", data, field * 4)[0]) for field in (5, 6))
    top_row = struct.unpack_from(f"<{columns}f", data, directory * 4)
    assert top_row == (-1.0,) * columns


@pytest.mark.parametrize("exit_effect", ["scatter_out", "converge_out", "utopia"])
def test_lyric_exit_stays_within_occupied_tiles(
    exit_effect: Literal["scatter_out", "converge_out", "utopia"],
):
    text = "ABCD"
    source = LyricSource("row", 2, 5, text, (LyricUnit(0, 4, (LyricSegment(2, 5),)),))
    hook = Scene().add(Track(
        source=(source,), size=48, border=2,
        transitions=TransitionPreset(enter="fade", exit=exit_effect),
    )).compile_hook()
    data = bytes.fromhex(hook.split(b"//!TEXTURE KARADATA\n", 1)[1].splitlines()[3].decode())
    columns, directory = (int(struct.unpack_from("<f", data, field * 4)[0]) for field in (5, 6))
    assert struct.unpack_from(f"<{columns}f", data, directory * 4) == (-1.0,) * columns


def test_opacity_only_transition_uses_simple_motion_without_fixed_strokes():
    source = LyricSource("row", 2, 5, "AB", (LyricUnit(0, 2, (LyricSegment(2, 5),)),))
    hook = Scene().add(Track(
        source=(source,), border=2, transitions=TransitionPreset(enter="fade", exit="fade"),
    )).compile_hook()
    assert b"bool variablePen=0==1" in hook
    assert b"bool useFixed=variablePen || (0==1" in hook
    assert b"#if 0\nstruct KaraPose" in hook


def test_chapter_reset_and_unpaired_last_line_are_independent():
    from dataclasses import replace

    source = tuple(
        LyricSource(name, t, t + 0.5, name, (LyricUnit(0, len(name), (LyricSegment(t, t + 0.5),)),),
                    chapter=chapter)
        for name, t, chapter in (("A", 2, "verse"), ("B", 4, "verse"), ("C", 6, "verse"),
                                 ("D", 16, "chorus"), ("E", 18, "chorus"))
    )
    track = Track(source=source, font="DejaVu Sans")

    def placements(item):
        scene = Scene().add(item)
        lines = scene.layout().tracks[0].lines
        centers = [line.bounds.center.x for line in lines]
        return [line.row for line in lines], centers

    rows, centers = placements(track)
    assert rows == [0, 1, 0, 0, 1]
    assert centers[0] < 960 < centers[1]
    assert centers[2] == pytest.approx(960)
    assert placements(replace(track, center_unpaired_last_line=False))[1][2] < 960
    continued, continued_centers = placements(replace(track, reset_on_chapter=False))
    assert continued == [0, 1, 0, 1, 0]
    assert continued_centers[2] < 960
    assert continued_centers[-1] == pytest.approx(960)


def test_row_continuity_can_span_chapters_or_stay_with_the_selected_lyrics():
    source = tuple(
        replace(_cue_line(name, time, time + .5), chapter=chapter)
        for name, time, chapter in (("A", 4, "verse"), ("B", 8, "chorus"), ("C", 12, "chorus"))
    )
    track = Track(source, preview=1, tail=.5, reset_on_chapter=False, row_continuity=RowContinuity())
    first, following, _ = _cue_rows(track)
    assert first.display[0] == following.display[0] == pytest.approx(3)

    track = replace(track, row_continuity=RowContinuity(chapters=("chorus",)))
    first, following, last = _cue_rows(track)
    assert first.display == pytest.approx([3, 5])
    assert following.display[0] == last.display[0] == pytest.approx(7)


def test_row_continuity_holds_visible_rows_in_selected_chapter_and_excludes_solos():
    source = tuple(
        LyricSource(name, t, t + .5, "A", (LyricUnit(0, 1, (LyricSegment(t, t + .5),)),),
                    chapter=chapter)
        for name, t, chapter in (("A", 4, "verse"), ("B", 8, "verse"), ("solo", 9, "verse"),
                                 ("C", 12, "verse"), ("D", 16, "verse"),
                                 ("E", 30, "chorus"), ("F", 34, "chorus"))
    )
    track = Track(source, preview=1, tail=.5, row_continuity=RowContinuity(chapters=("verse",)))
    track = track.with_line_placement("solo", SoloLine(region=Rect(0, 0, 1920, 250)))
    lines = {row.id: row for row in _cue_rows(track)}
    assert lines["A"].display == pytest.approx([3, 10.7])
    assert lines["B"].display == pytest.approx([3, 14.7])
    assert lines["solo"].display == pytest.approx([8, 10])
    assert lines["C"].display == pytest.approx([11, 17])
    assert lines["D"].display == pytest.approx([15, 17])
    assert lines["E"].display == pytest.approx([29, 31])
    assert lines["F"].display == pytest.approx([33, 35])
    assert Scene().add(track).compile_hook()
    with pytest.raises(ValueError, match="unknown row-continuity chapter: outro"):
        _cue_rows(replace(track, row_continuity=RowContinuity(chapters=("outro",))))


def test_local_section_restart_keeps_chapter_metadata_and_restarts_preview():
    source = tuple(replace(_cue_line(str(i), t, t + 1), chapter="verse")
                   for i, t in enumerate((4, 8, 12, 16, 20)))
    track = Track(source, preview=1, tail=.5, reset_on_chapter=False,
                  row_continuity=RowContinuity(chapters=("verse",)))
    track = track.with_line_placement("1", TrackRow(start_section=True))
    scene = Scene().add(track)
    lines = [hit.line for hit in scene.measure(track, {s.id: LyricSpan(line=s.id) for s in source}).values()]
    assert {line.chapter for line in lines} == {"verse"}
    assert [line.row for line in lines] == [0, 0, 1, 0, 1]
    assert lines[0].bounds.x + lines[0].bounds.width / 2 == pytest.approx(960)
    assert lines[0].display == pytest.approx([3, 5.5])
    assert lines[1].display[0] == lines[2].display[0] == pytest.approx(7)


def test_row_continuity_preserves_the_closing_hold_at_a_chapter_boundary():
    source = (
        replace(_cue_line("first", 1, 2), chapter="verse"),
        replace(_cue_line("second", 6, 7), chapter="coda"),
    )
    track = Track(source, preview=1, tail=3, row_continuity=RowContinuity(),
                  transitions=TransitionPreset(enter="fade", exit="fade", enter_duration=.4, exit_duration=.4))
    first, following = _cue_rows(track)
    assert first.display[1] == pytest.approx(5)
    assert following.display[0] == pytest.approx(5.3)


@pytest.mark.parametrize("boundary", ("chapter", "manual"))
def test_row_continuity_uses_ordinary_handoffs_between_sections(boundary):
    source = (
        replace(_cue_line("first", 3, 4), chapter="verse"),
        replace(_cue_line("second", 5.3, 6.3),
                chapter="coda" if boundary == "chapter" else "verse"),
    )
    track = Track(source, rows=1, preview=3, tail=2, reset_on_chapter=False,
                  row_continuity=RowContinuity(),
                  transitions=TransitionPreset(enter="fade", exit="fade", enter_duration=.5, exit_duration=.4))
    first, following = _cue_rows(track)
    assert first.display[1] == following.display[0] == pytest.approx(4.8)

    separate = (
        replace(track, reset_on_chapter=True) if boundary == "chapter"
        else track.with_line_placement("second", TrackRow(start_section=True))
    )
    first, following = _cue_rows(separate)
    assert first.display[1] == pytest.approx(4.5)
    assert following.display[0] == pytest.approx(4.8)


def test_row_fit_balances_a_pair_without_overriding_authored_alignment():
    source = (_cue_line("first", 3, 4), _cue_line("second", 5, 6))
    track = Track(source, font="DejaVu Sans", row_step=170)
    original = _cue_rows(track)
    fitted = _cue_rows(replace(track, row_fit=RowFit()))
    inward = fitted[0].origin.x - original[0].origin.x
    assert inward > 0
    assert fitted[1].origin.x - original[1].origin.x == pytest.approx(-inward)
    assert [row.origin.y for row in original] == [row.origin.y for row in fitted]
    local = track.with_line_placement("first", TrackRow(align="left"))
    assert _cue_rows(replace(local, row_fit=RowFit())) == _cue_rows(local)
    with pytest.raises(ValueError, match="row fit requires two horizontal rows"):
        _cue_rows(replace(track, rows=1, row_fit=RowFit()))


def test_row_fit_can_measure_vertical_clearance_without_moving_text_inward():
    source = (
        _cue_line("upper", 4, 7),
        _cue_line("lower", 5, 8),
    )
    track = Track(source, font="DejaVu Sans", size=80, anchor="top", row_reference="top")
    original = _cue_rows(track)
    fit = replace(track, row_fit=RowFit(balance=False, clearance=em(0.2)))
    upper, lower = _cue_rows(fit)
    assert [upper.origin.x, lower.origin.x] == [row.origin.x for row in original]
    assert lower.bounds.top - upper.bounds.bottom == pytest.approx(16)
    with pytest.raises(ValueError, match="row clearance must be finite and nonnegative"):
        _cue_rows(replace(track, row_fit=RowFit(clearance=-1)))
    with pytest.raises(ValueError, match="row clearance cannot be set with a fixed row step"):
        _cue_rows(replace(fit, row_step=150))


def test_measured_local_center_accounts_for_glyph_scale():
    class ScaledTrack(Track):
        def _portable_layer(self, source):
            layer = super()._portable_layer(source)
            cast(dict[str, object], layer["layout"]).update(scaleX=200, scaleY=150)
            return layer

    source = (_cue_line("line", 4, 7),)
    track = ScaledTrack(source, size=60, rows=1)
    hit = Scene().add(track).measure(track, {"glyph": LyricSpan("line")})["glyph"]
    for cell in hit.body:
        assert cell.local_center.x * 2 == pytest.approx(cell.bounds.center.x - cell.origin.x)
        assert cell.local_center.y * 1.5 == pytest.approx(cell.bounds.center.y - cell.origin.y)


def test_replacement_material_inputs_are_visible_to_scene_callers():
    effect = LyricReplacement(
        LyricSpan("line"), "B",
        materials=(MaterialClip("tint", arguments=(PaintInput("strength", 0.5),)),),
    )
    scene = Scene().add(Track((_cue_line("line", 4, 7),), replacements=(effect,)))
    assert scene.material_inputs() == {"strength": 0.5}


def test_row_continuity_holds_unpaired_rows_by_default_and_can_release_them():
    source = (
        _cue_line("first", 4, 9),
        _cue_line("second", 5, 8),
        _cue_line("last", 10.3, 11),
    )
    track = Track(source, preview=5, row_continuity=RowContinuity(),
                  transitions=TransitionPreset(enter="fade", exit="fade", enter_duration=.5, exit_duration=.4))
    first, second, last = _cue_rows(track)
    assert first.display[1] == last.display[0] == pytest.approx(9.8)
    assert second.display[1] == last.display[1] == pytest.approx(12)

    first, second, last = _cue_rows(replace(track, row_continuity=RowContinuity(hold_unpaired_rows=False)))
    assert first.display[1] == last.display[0] == pytest.approx(9.8)
    assert [second.display[1], last.display[1]] == pytest.approx([9, 12])


def test_row_fit_uses_visibility_after_a_chapter_handoff():
    verse_lower = LyricSource("verse-lower", 7, 10, "A", (
        LyricUnit(0, 1, (LyricSegment(7, 10, reading="A"),)),
    ), chapter="verse")
    verse = (replace(_cue_line("verse-upper", 4, 5), chapter="verse"), verse_lower)
    coda = (
        replace(_cue_line("coda-upper", 12, 13), chapter="coda"),
        replace(_cue_line("coda-lower", 14, 15), chapter="coda"),
    )
    track = Track(verse + coda, font="DejaVu Sans", preview=3,
                  row_continuity=RowContinuity(), row_fit=RowFit())
    _, lower, following, _ = _cue_rows(track)
    isolated, _ = _cue_rows(replace(track, source=coda))
    assert isolated.display[0] < lower.display[1] < following.display[0]
    assert following.origin.y == pytest.approx(isolated.origin.y)


def test_unrotated_draw_serializes_the_same_zero_coefficients_as_browser_json():
    draw = PathDraw(VectorPath.circle(3), 1, 2, position=Vec2(30, 60), scale=Vec2(2, 3))
    value = cast(list[float], draw.to_portable("circle")["transform"])
    assert value == [2, 0, 0, 3, 30, 60]
    assert all(math.copysign(1, zero) == 1 for zero in value[1:3])


def test_relative_keyframes_preserve_pose_and_easing():
    relative = Motion.from_relative_keyframes(10.5, Keyframe(0, easing="ease_out"), Keyframe(0.5, x=32))
    absolute = Motion((Keyframe(10.5, easing="ease_out"), Keyframe(11, x=32)))
    assert relative == absolute


def test_color_rgb_adjustments_keep_alpha():
    color = Color(31, 64, 240, 90)
    assert color.lighten(0.5) == Color(143, 160, 248, 90)
    assert color.scale_rgb(1.5) == Color(46, 96, 255, 90)


def test_keyframe_motion_serializes_the_same_zero_coordinates_as_browser_json():
    motion = Motion((Keyframe(0, x=-0.0, y=-0.0), Keyframe(1, x=-0.0, y=5)))
    wire = cast(dict[str, Any], motion.to_portable())
    layer, = wire["layers"]
    tween, = layer["timeline"]["clips"]
    base = layer["base"]["position"]
    target = tween["motion"]["target"]["position"]
    assert base == [0, 0]
    assert target == [0, 5]
    assert all(math.copysign(1, value) == 1 for value in (*base, *target))


def test_track_shapes_word_space_and_outline_clearance_from_typed_settings():
    source = (LyricSource("line", 1, 2, "AA AA", (LyricUnit(0, 5, (LyricSegment(1, 2),)),)),)
    track = Track(source, font="DejaVu Sans", size=100, border=4)

    def width(item):
        return _cue_rows(item)[0].bounds.width

    assert width(replace(track, space_width_percent=36)) - width(track) == pytest.approx(16)
    assert width(replace(track, min_outline_gap=14)) > width(track)


def test_track_can_space_rows_by_their_measured_top_including_readings():
    source = (
        LyricSource("plain", 1, 2, "AA", (LyricUnit(0, 2, (LyricSegment(1, 2),)),)),
        LyricSource("reading", 3, 4, "AA", (LyricUnit(0, 2, (LyricSegment(3, 4, "read"),)),)),
    )
    track = Track(source, font="DejaVu Sans", ruby_font="DejaVu Sans", anchor="top", row_step=155)
    spans = {line.id: LyricSpan(line.id) for line in source}

    def top_distance(layout):
        bounds = Scene().add(layout).measure(layout, spans)
        return bounds["reading"].line.bounds.top - bounds["plain"].line.bounds.top

    assert top_distance(track) < 155
    assert top_distance(replace(track, row_reference="top")) == pytest.approx(155)


def test_shared_document_is_serialized_once_across_tracks_and_groups():
    document = Document.from_lyrics(tuple(
        replace(_cue_line(str(channel), 4, 5), midi_channel=channel)
        for channel in (0, 1)
    ))
    first = Track(document, select=SourceFilter(midi_channels=(0,)), font="DejaVu Sans")
    second = replace(first, select=SourceFilter(midi_channels=(1,)), font="DejaVu Serif")
    scene = Scene().add(first, Group(draws=(second,), position=Vec2(0, -200)))
    payload, fonts = scene.export_portable()
    entries = cast(list[dict[str, Any]], payload["draws"])
    layers = (entries[0]["track"], entries[1]["group"]["draws"][0]["track"])
    [shared] = cast(list[object], payload["lyricSources"])
    assert shared == document.to_portable()
    assert all(layer["sourceRef"] == 0 and "source" not in layer for layer in layers)
    assert scene.measure(first, {"body": LyricSpan(line="0")})["body"].line.id == "0"
    assert scene.measure(second, {"body": LyricSpan(line="1")})["body"].line.id == "1"
    hook = compile_hook(payload, fonts=fonts)
    for layer in layers:
        del layer["sourceRef"]
        layer["source"] = shared
    del payload["lyricSources"]
    assert compile_hook(payload, fonts=fonts) == hook


def test_optional_authoring_fields_are_omitted_from_the_portable_scene():
    source = (
        _cue_line("first", 3, 4),
        _cue_line("second", 6, 7),
    )
    first_row = TrackRow(row=0)
    track = Track(
        source, font="DejaVu Sans",
        effects=(LyricEffect(LyricSpan("first"), sung_fill=Color.hex("f90")),),
        replacements=(LyricReplacement(LyricSpan("second"), "B"),),
        particles=ParticlePreset("twinkle"),
    ).with_line_placement("first", first_row).with_line_placement("second", SoloLine())
    scene = Scene().add(track)
    payload, fonts = scene.export_portable()
    assert first_row.to_portable()["row"] == 0
    assert "null" not in json.dumps(payload)
    assert compile_hook(payload, fonts=fonts) == scene.compile_hook()


def test_solo_line_uses_single_line_geometry_and_skips_the_row_cycle():
    from dataclasses import replace

    from kara_templater import Rect

    source = tuple(
        LyricSource(str(i), i * 2 + 1, i * 2 + 2, word,
                    (LyricUnit(0, len(word), (LyricSegment(i * 2 + 1, i * 2 + 2, "ruby" if i == 1 else None),)),))
        for i, word in enumerate(("Ab", "gy", "Ij", "Zd"))
    )
    track = Track(source=source, rows=2, font="DejaVu Sans", region=Rect(20, 60, 800, 320))

    def lines(item):
        return Scene().add(item).layout().tracks[0].lines

    modified = lines(track.with_line_placement("1", SoloLine()))
    standalone = lines(replace(track, source=(source[1],), rows=1, anchor="center"))[0]
    assert modified[1].origin.to_list() == pytest.approx(standalone.origin.to_list())
    assert modified[1].bounds.center.to_list() == pytest.approx((420, 220))
    assert [line.row for line in modified] == [0, None, 1, 0]
    last = modified[3]
    assert last.bounds.center.x == pytest.approx(420)
    assert lines(track.with_line_placement("1", TrackRow(row=0)))[1].row == 0
    shifted = lines(
        replace(track, row_offsets={0: Vec2(10, -20)})
        .with_line_placement("1", SoloLine())
        .with_line_placement("2", TrackRow(offset=Vec2(-6, 9)))
    )
    for before, after, [dx, dy] in zip(modified, shifted, [(10, -20), (0, 0), (-6, 9), (10, -20)], strict=True):
        assert after.origin.to_list() == pytest.approx((before.origin + Vec2(dx, dy)).to_list())
    with pytest.raises(ValueError, match="row offset 2 is outside the track"):
        lines(replace(track, row_offsets={2: Vec2(0, 10)}))
    with pytest.raises(ValueError, match="unknown line placement ID: missing"):
        lines(track.with_line_placement("missing", TrackRow(row=1)))


def test_required_overlap_reports_lines_and_can_use_an_extra_region():
    from kara_templater import Rect

    source = tuple(
        LyricSource(name, start, end, "Hold",
                    (LyricUnit(0, 4, (LyricSegment(start, end),)),))
        for name, start, end in (("a", 10., 14.), ("b", 13., 15.), ("c", 13.8, 16.))
    )
    track = Track(source=source, font="DejaVu Sans")
    with pytest.raises(ValueError, match=r"lines a and c.*13\.8.*14\.0"):
        Scene().add(track).layout()
    scene = Scene().add(track.with_line_placement("c", SoloLine(region=Rect(0, 0, 1920, 320))))
    lines = scene.layout().tracks[0].lines
    assert [l.timing for l in lines] == [(10., 14.), (13., 15.), (13.8, 16.)]
    assert lines[1].display[0] < lines[0].timing[1]
    assert scene.compile_hook()


def test_requested_tail_does_not_fix_the_entrance_and_exit_durations():
    from dataclasses import replace

    lyrics = (
        _cue_line("outgoing", 3, 4),
        _cue_line("incoming", 4.6, 5.6),
    )
    transition = TransitionPreset(enter_duration=0.8, exit_duration=0.2)
    track = Track(source=lyrics, rows=1, tail=0.2, transitions=transition)
    outgoing, incoming = _cue_rows(track)
    assert outgoing.display[1] == pytest.approx(4.12)
    assert incoming.display[0] == pytest.approx(4.12)
    assert Scene().add(track).compile_hook()

    for tail in (None, 0.2):
        fixed = replace(track, tail=tail, transitions=replace(transition, fit="preserve"))
        with pytest.raises(ValueError, match=r"lines outgoing and incoming.*3\.800.*4\.200"):
            Scene().add(fixed).compile_hook()


def test_particles_reserve_their_flight_only_when_the_preset_requests_it():
    from dataclasses import replace

    lyrics = (
        _cue_line("first", 3, 3.15),
        _cue_line("next", 3.45, 4),
    )
    particles = ParticlePreset("twinkle", seed=4, rate=24)
    track = Track(source=lyrics, rows=1, tail=0.1, particles=particles)
    assert Scene().add(track).compile_hook()
    protected = replace(track, particles=replace(particles, reserve_lifetime=True))
    with pytest.raises(ValueError, match="lines first and next.*required windows overlap"):
        Scene().add(protected).compile_hook()


def test_nested_lyric_schedule_is_used_for_measurement_and_hook_export(tmp_path: Path):
    def track(name: str) -> Track:
        unit = LyricUnit(0, 1, (LyricSegment(3, 4),))
        source = LyricSource(name, 3, 4, "A", (unit,))
        return Track(source=(source,), rows=1, font="DejaVu Sans")

    first, second = track("first"), track("second")
    scene = Scene().add(Group(draws=(Group(draws=(first, second)),)))
    report = scene.layout()
    assert report.conflicts == (LayoutConflict(
        LayoutLineLocation((0, 0, 0), None, "first"),
        LayoutLineLocation((0, 0, 1), None, "second"),
        Interval(3, 4),
    ),)
    tracks = report.tracks
    assert [track.path for track in tracks] == [(0, 0, 0), (0, 0, 1)]
    by_line = scene.measure(second, {"glyph": LyricSpan("second")})
    assert by_line["glyph"].timing == (3, 4)
    assert by_line["glyph"].line == tracks[1].lines[0]
    with pytest.raises(ValueError, match=r'mandatory lyrics overlap.*first.*second.*3\.000.*4\.000'):
        scene.compile_hook()
    with pytest.raises(ValueError, match="mandatory lyrics overlap"):
        scene.prepare()
    with pytest.raises(ValueError, match="mandatory lyrics overlap"):
        scene.export(tmp_path / "conflict.hook")
    assert not (tmp_path / "conflict.hook").exists()

    solo = Scene().add(Group(draws=(first,), position=Vec2(100, 40)))
    assert solo.measure(first, {"glyph": LyricSpan("first")})["glyph"].timing == (3, 4)
    assert b"//!HOOK MAIN" in solo.compile_hook()


def test_track_ids_locate_shared_source_inside_reordered_groups():
    document = Document(
        lyric_sources=(LyricSource("verse", 2, 3, "A", (LyricUnit(0, 1, (LyricSegment(2, 3),)),)),),
    )
    main = Track(document, id="main", rows=1, font="DejaVu Sans", region=Rect(0, 0, 500, 190))
    echo = replace(main, id="echo", region=Rect(0, 200, 500, 190))
    selections = {"verse": LyricSpan("verse")}

    for left, right in ((main, echo), (echo, main)):
        scene = Scene().add(Group((left,)), Group((Group((right,)),)))
        assert "lyricSources" in scene.to_portable()
        layout = scene.layout().tracks
        assert [track.id for track in layout] == [left.id, right.id]
        measured = scene.measure("echo", selections)
        assert measured == scene.measure(echo, selections)
        assert measured["verse"].line.ref == LineRef("echo", "verse")
        assert (
            measured["verse"].bounds.center.y
            - scene.measure("main", selections)["verse"].bounds.center.y
        ) == pytest.approx(200)
        with pytest.raises(ValueError, match='unknown track ID: "missing"'):
            scene.measure("missing", selections)

    duplicate = Scene().add(main, Group((replace(echo, id="main"),)))
    with pytest.raises(ValueError, match='duplicate track ID: "main"'):
        duplicate.layout()
    with pytest.raises(ValueError, match='duplicate track ID: "main"'):
        duplicate.compile_hook()
    with pytest.raises(ValueError, match="track ID must be a nonblank string"):
        replace(main, id=" ")


def test_layout_measures_syllables_with_each_note_and_actual_body_geometry():
    line = LyricSource("verse", 2, 5, "AB", (
        LyricUnit(0, 1, (LyricSegment(2, 2.5, "a"), LyricSegment(3, 4))),
        LyricUnit(1, 2, (LyricSegment(4, 5),)),
    ), chapter="verse")
    track = Track((line,), id="vocal", font="DejaVu Sans")
    scene = Scene().add(track)
    [summary] = scene.layout().tracks[0].lines
    [detailed] = scene.layout(include_syllables=True).tracks[0].lines
    [a, b] = detailed.syllables
    spans = {"a": LyricSpan.text("verse", "A")}
    measured = scene.measure("vocal", spans, target="body")["a"]
    combined = scene.measure("vocal", spans)["a"]
    assert combined.ruby and combined.body_ink_bounds() == measured.body[0].ink
    reading = scene.measure("vocal", spans, target="ruby")["a"]
    with pytest.raises(ValueError, match="no visible body ink"):
        reading.body_ink_bounds()
    assert not summary.syllables
    assert summary == measured.line == replace(detailed, syllables=())
    assert summary.ref == LineRef("vocal", "verse")
    assert summary.chapter == "verse"
    assert summary.source_timing == (2, 5) and summary.source_record == 0
    assert a.index == 0 and a.body_range == (0, 1)
    assert a.bounds == measured.bounds and a.timing == (2, 4)
    assert a.segments == ((2, 2.5), (3, 4))
    assert b.segments == ((4, 5),)


def test_line_morph_names_the_display_instance():
    def line(id: str, start: float) -> LyricSource:
        return LyricSource(id, start, start + 1, "A", (LyricUnit(0, 1, (LyricSegment(start, start + 1),)),))

    outgoing = Track(
        (line("verse", 1),), id="main", rows=1, font="DejaVu Sans", preview=0, tail=0,
        region=Rect(0, 0, 500, 190), transitions=TransitionPreset(enter="none", exit="none"),
    )
    incoming = replace(outgoing, id="echo", source=(line("verse", 4),), region=Rect(0, 200, 500, 190))
    qualified = Scene(end=6).add(incoming, outgoing).morph_lines(LineRef("main", "verse"), LineRef("echo", "verse"))
    expected = Scene(end=6).add(replace(incoming, source=(line("refrain", 4),)), outgoing).morph_lines("verse", "refrain")
    assert qualified.compile_hook() == expected.compile_hook()
    ambiguous = Scene(end=6).add(incoming, outgoing).morph_lines("verse", LineRef("echo", "verse"))
    with pytest.raises(ValueError, match=r"ambiguous lyric morph line .* specify its track"):
        ambiguous.compile_hook()


def test_reused_line_label_does_not_hide_a_conflict_between_sources():
    one = Document.from_lyrics((_cue_line("verse", 2, 4),))
    two = Document.from_lyrics((_cue_line("verse", 3, 5),))
    main = Track(one, id="main", rows=1, font="DejaVu Sans")
    echo = replace(main, id="echo", source=two)
    scene = Scene().add(main, echo)
    [conflict] = scene.layout().conflicts
    assert conflict.previous.ref == LineRef("main", "verse")
    assert conflict.next.ref == LineRef("echo", "verse")
    assert conflict.window == (3, 4)
    with pytest.raises(ValueError, match=r'"verse" at "main".*"verse" at "echo".*3\.000.*4\.000'):
        scene.compile_hook()

    reused = replace(echo, source=one)
    assert Scene().add(main, reused).layout().conflicts
    layered = Scene().add(main, replace(reused, layout_role="overlay"))
    assert layered.layout().conflicts == ()
    assert layered.compile_hook()


def test_cross_group_collision_uses_composed_canvas_transform_and_visible_window():
    first = Track(
        (_cue_line("first", 2, 5),),
        id="first", font="DejaVu Sans", rows=1, anchor="center", region=Rect(0, 0, 200, 200),
    )
    second = replace(
        first, id="second", source=(_cue_line("second", 3, 6),),
        region=Rect(400, 0, 200, 200),
    )
    left = Group((first,), end=3.8)
    right = Group(
        (Group((second,), rotation=90, scale=Vec2(.5, .5), start=3.4),),
        position=Vec2(150, -150), end=4.5,
    )
    scene = Scene().add(left, right)
    report = scene.layout()
    assert report.conflicts == (LayoutConflict(
        LayoutLineLocation((0, 0), "first", "first"),
        LayoutLineLocation((1, 0, 0), "second", "second"),
        Interval(3.4, 3.8),
    ),)
    tracks = report.tracks
    transform = tracks[1].transform
    assert transform is not None
    assert transform.point(Vec2(500, 100)).to_list() == pytest.approx((100, 100))
    assert tracks[1].visible == (3.4, 4.5)
    for compile_scene in (scene.compile_hook, scene.prepare):
        with pytest.raises(ValueError, match=r'"first".*"second".*3\.400.*3\.800'):
            compile_scene()
    assert Scene().add(left, replace(right, position=Vec2(420, -150))).compile_hook()
    disjoint = Scene().add(replace(left, end=3.4), right)
    assert disjoint.layout().conflicts == ()
    assert disjoint.measure(first, {"one": LyricSpan("first")}) == Scene().add(first).measure(
        first, {"one": LyricSpan("first")}
    )
    assert disjoint.compile_hook()


def test_cross_group_handoff_trims_padding_used_by_measurement_and_export():
    first = Track(
        (_cue_line("first", 2, 3),),
        font="DejaVu Sans", rows=1, preview=2, tail=2, lane_gap=0,
        transitions=TransitionPreset(enter="none", exit="none"),
    )
    second = replace(first, source=(_cue_line("second", 4, 5),))
    scene = Scene().add(Group((first,), end=4.5), Group((second,), start=2.5))
    report = scene.layout()
    before, after = report.tracks
    assert report.conflicts == ()
    assert before.lines[0].display == (0, 4)
    assert after.lines[0].display == (4, 7)
    assert scene.measure(second, {"next": LyricSpan("second")})["next"].display == (4, 7)
    with scene.prepare() as prepared:
        assert prepared.export_hook() == scene.compile_hook()

    clipped = Scene().add(Group((first,)), Group((second,), end=2.6))
    assert clipped.layout().conflicts == ()
    assert clipped.measure(second, {"preview": LyricSpan("second")})["preview"].display[0] == 2.6
    assert clipped.compile_hook()


@pytest.mark.parametrize("start", (2.5, 4.0))
def test_group_motion_keeps_track_local_timing_without_static_cross_track_handoffs(start):
    lead = Track(
        (_cue_line("lead", 2, 3),),
        font="DejaVu Sans", rows=1, preview=2, tail=2, lane_gap=0,
        transitions=TransitionPreset(enter="none", exit="none"),
    )
    moving = replace(lead, source=(
        _cue_line("first", start, start + 1),
        _cue_line("next", 7, 8),
    ))
    motion = Motion((Keyframe(0), Keyframe(1, y=-300)))
    scene = Scene().add(lead, Group((Group((moving,)),), motion=motion))
    report = scene.layout()

    assert report.conflicts == ()
    assert report.tracks[1].transform is None
    for placed, track in zip(report.tracks, (lead, moving), strict=True):
        assert placed.lines == Scene().add(track).layout().tracks[0].lines
    assert scene.compile_hook()

    static = Scene().add(lead, Group((moving,)))
    if start < 3:
        assert static.layout().conflicts
    else:
        assert static.layout().tracks[0].lines[0].display[1] == 4


def test_opacity_only_keyframes_keep_a_fixed_canvas_transform_for_handoffs():
    first = Track(
        (_cue_line("first", 2, 5),),
        font="DejaVu Sans", rows=1,
    )
    second = replace(first, source=(_cue_line("second", 3, 6),))
    fade = Motion((Keyframe(0, x=-300, opacity=0), Keyframe(1, x=-300), Keyframe(2, x=-300, opacity=.5)))
    group = Group((second,), position=Vec2(300, 0), motion=fade)
    report = Scene().add(first, group).layout()
    assert report.tracks[1].transform == report.tracks[0].transform
    assert report.conflicts[0].window == (3, 5)


def test_row_morph_can_share_its_window_with_another_vocal_track():
    first = Track(
        (_cue_line("out", 2, 3), _cue_line("in", 4, 5)),
        font="DejaVu Sans", rows=1, preview=0, tail=0, lane_gap=0,
        transitions=TransitionPreset(enter="none", exit="none", morph=.5),
    )
    second = replace(first, source=(_cue_line("other", 3.6, 3.9),), transitions=None)
    scene = Scene().add(first, second)
    report = scene.layout()
    assert report.conflicts == ()
    assert report.tracks[0].morphs[0].window == (3.5, 4)
    assert report.tracks[1].lines[0].display == (3.6, 3.9)
    assert scene.compile_hook()


@pytest.mark.parametrize("factory", [SignalCue, WipeCue])
def test_registered_cue_path_is_scaled_and_uses_the_authored_geometry(factory):
    unit = LyricUnit(0, 1, (LyricSegment(3, 4),))
    source = LyricSource("line", 3, 4, "A", (unit,))

    def make_scene(size):
        cue = factory(steps=2, shape=CuePath("stamp"), size=size)
        return Scene().add(Track(source=(source,), font="DejaVu Sans", cues={"pickup": cue},
                                 line_cues={source.id: (LyricCue("start", "pickup"),)}))

    scene = make_scene(24)
    with pytest.raises(ValueError, match="unknown cue path: stamp"):
        scene.layout()
    triangle = VectorPath.polygon(((0, 0), (1, 0), (0, 1)))
    scene.register_path("stamp", triangle)
    first = scene.compile_hook()
    if factory is WipeCue:
        tracks = scene.layout().tracks
        part = tracks[0].lines[0].cues[0].parts[0]
        assert (part.kind, part.name) == ("path", "stamp")
        assert part.clip
    larger = make_scene(44)
    larger.register_path("stamp", triangle)
    assert first != larger.compile_hook()
    other = make_scene(24)
    other.register_path("stamp", VectorPath.polygon(((0, 0), (1, 0), (1, 1), (0, 1))))
    assert first != other.compile_hook()


def test_phase_override_and_selection_share_portable_lyric_geometry():
    from dataclasses import replace

    from kara_templater import LyricEffect, LyricSpan, PhaseMotion, Slide, four_way_in

    line = LyricSource("verse", 1, 3, "ABAB", tuple(
        LyricUnit(i, i + 1, (LyricSegment(1 + i * .5, 1.5 + i * .5, ch),))
        for i, ch in enumerate("abab")
    ))
    span = LyricSpan.text("verse", "AB", occurrence=2)
    accent = LyricEffect(LyricSpan(), sung_outline=Color.hex("441122"), binding="edge")
    track = Track(
        (line,), font="DejaVu Sans", size=36,
        highlight=WipeHighlight(Color.hex("FFEEDD")),
        transitions=TransitionPreset(enter_by_line={"verse": four_way_in()}),
        effects=(accent, LyricEffect(span.with_reading("b"), target="ruby",
                                     binding="edge", mode="remove")),
    )
    scene = Scene(width=320, height=180).add(track)
    hit = scene.measure(track, {"word": span.with_reading("b")})["word"]
    assert [g.text for g in hit.glyphs] == ["A", "B", "b"]
    assert hit.timing == (2, 3)
    assert hit.ruby[0].body_range == (3, 4)
    assert hit.bounds.width > 0
    baseline = scene.compile_hook()
    alternating = PhaseMotion((Slide(Vec2(0, -.5)), Slide(Vec2(0, .5))), stagger=.3)
    local = PhaseMotion((lerp_motion(0, 1, from_rotation=18, from_opacity=0),), target="ruby")
    for phase in (alternating, local):
        alternate = replace(track, transitions=TransitionPreset(enter_by_line={"verse": phase}))
        assert Scene(width=320, height=180).add(alternate).compile_hook() != baseline
    missing = replace(track, effects=(LyricEffect(span, binding="unbound", mode="remove"),))
    with pytest.raises(ValueError, match="does not exist"):
        Scene().add(missing).layout()
    with pytest.raises(ValueError, match="unknown transition override line"):
        Scene().add(replace(track, transitions=TransitionPreset(exit_by_line={"typo": local}))).layout()


def test_all_phrase_occurrences_and_explicit_shared_reading_expansion():
    from kara_templater import LyricSpan

    units = tuple(LyricUnit(i, i+2, (LyricSegment(i+1, i+2, "かき"),)) for i in (0, 2))
    track = Track((LyricSource("line", 1, 4, "ABAB", units),), font="DejaVu Sans", size=36)
    scene = Scene().add(track)
    partial = LyricSpan.text("line", "B", occurrence="all")
    with pytest.raises(ValueError, match="splits a shared reading"):
        scene.measure(track, {"hit": partial})
    expanded = LyricSpan.text("line", "B", occurrence="all", boundary="expand")
    hit = scene.measure(track, {"hit": expanded.with_reading("き", occurrence="all")})["hit"]
    assert [g.text for g in hit.body] == list("ABAB")
    assert [g.text for g in hit.ruby] == ["き", "き"]
    assert hit.readings_for(hit.body[0]) == (hit.ruby[0],)
    assert hit.readings_for(hit.body[-1]) == (hit.ruby[-1],)


def test_chapter_ruby_motion_skips_plain_lines_and_legacy_paint_is_diagnosed():
    from kara_templater import LyricEffect, LyricSpan, compile_hook

    lines = tuple(
        LyricSource(ch, i, i + 1, ch, (LyricUnit(0, 1, (LyricSegment(i, i+1, reading),)),),
                    chapter="verse")
        for i, (ch, reading) in enumerate((("A", None), ("B", "び")), start=1)
    )
    ruby = LyricEffect(LyricSpan(chapter="verse"), target="ruby", clock="release",
                      clock_offset=-.1, motion=lerp_motion(0, .15, to_rotation=10))
    scene = Scene().add(Track(lines, effects=(ruby,), tail=.5))
    assert scene.compile_hook()
    raw = cast(dict[str, Any], scene.to_portable())
    raw["draws"][0]["track"]["output"]["sungAccents"] = []
    with pytest.raises(ValueError, match="unknown field `sungAccents`"):
        compile_hook(raw)


def test_stipple_morph_preset_and_explicit_line_morph_validation_and_compilation():
    accent = Color(217, 119, 87)
    shape = VectorPath.star(4, 1, 0.45)
    preset = TransitionPreset(
        morph=0.8, morph_style="stipple", morph_accent=accent,
        morph_particle_shape=shape,
    )
    portable = preset.to_portable()
    assert portable["morph"] == 0.8
    assert portable["morphStyle"] == "stipple"
    assert portable["morphAccent"] == accent.to_u32()
    assert portable["morphParticleShape"] == shape.to_portable()

    with pytest.raises(ValueError, match="morph_matching requires morph_style"):
        TransitionPreset(
            morph=0.8, morph_style="stipple", morph_matching="shape"
        ).to_portable()
    with pytest.raises(ValueError, match="morph_accent requires morph_style"):
        TransitionPreset(morph=0.8, morph_accent=accent).to_portable()
    with pytest.raises(ValueError, match="morph_particle_shape requires morph_style"):
        TransitionPreset(morph=0.8, morph_particle_shape=shape).to_portable()

    lines = (
        LyricSource(
            "l1",
            1.0,
            2.0,
            "AB",
            (
                LyricUnit(0, 1, (LyricSegment(1.0, 1.5, "a"),)),
                LyricUnit(1, 2, (LyricSegment(1.5, 2.0),)),
            ),
        ),
        LyricSource(
            "l2",
            3.0,
            4.0,
            "CD",
            (
                LyricUnit(0, 1, (LyricSegment(3.0, 3.5, "c"),)),
                LyricUnit(1, 2, (LyricSegment(3.5, 4.0),)),
            ),
        ),
    )
    track_no_morph = Track(
        lines,
        rows=1,
        font="DejaVu Sans",
        size=48,
        transitions=TransitionPreset(morph_style="stipple"),
    )
    with pytest.raises(ValueError, match="morphStyle requires a morph duration"):
        Scene(width=640, height=360, end=5.0).add(track_no_morph).compile_hook()

    stipple_track = Track(
        lines,
        rows=1,
        font="DejaVu Sans",
        size=48,
        preview=0,
        tail=0,
        transitions=preset,
    )
    path_track = replace(stipple_track, transitions=TransitionPreset(morph=0.8))
    stipple_hook = (
        Scene(width=640, height=360, end=5.0).add(stipple_track).compile_hook()
    )
    stipple_hook_repeat = (
        Scene(width=640, height=360, end=5.0).add(stipple_track).compile_hook()
    )
    path_hook = Scene(width=640, height=360, end=5.0).add(path_track).compile_hook()
    assert stipple_hook == stipple_hook_repeat
    assert stipple_hook != path_hook
    assert b"KARAMASK" in stipple_hook

    explicit_base = Track(
        lines,
        rows=1,
        font="DejaVu Sans",
        size=48,
        preview=0,
        tail=0,
        transitions=TransitionPreset(enter="none", exit="none"),
    )
    with pytest.raises(ValueError, match="matching requires style"):
        Scene(width=640, height=360, end=5.0).add(explicit_base).morph_lines(
            "l1", "l2", style="stipple", matching="shape"
        )
    with pytest.raises(ValueError, match="accent requires style"):
        Scene(width=640, height=360, end=5.0).add(explicit_base).morph_lines(
            "l1", "l2", accent=accent
        )
    with pytest.raises(ValueError, match="particle_shape requires style"):
        Scene().morph_lines("l1", "l2", particle_shape=shape)
    with pytest.raises(ValueError, match="particle shape requires nonempty closed contours"):
        Scene(width=640, height=360, end=5.0).add(explicit_base).morph_lines(
            "l1", "l2", style="stipple",
            particle_shape=VectorPath.polygon([(0, 0), (2, 2), (4, 1)], closed=False),
        ).compile_hook()

    explicit_hook = (
        Scene(width=640, height=360, end=5.0)
        .add(explicit_base)
        .morph_lines("l1", "l2", style="stipple", particle_shape=shape)
        .compile_hook()
    )
    assert explicit_hook


def test_stipple_wake_validation_and_compilation():
    from kara_templater import StippleWake, VectorPath, WipeHighlight

    with pytest.raises(ValueError, match="density"):
        StippleWake(density=0)
    with pytest.raises(ValueError, match="spread"):
        StippleWake(spread=-1)
    with pytest.raises(ValueError, match="lifetime"):
        StippleWake(lifetime=0)
    with pytest.raises(ValueError, match="size"):
        StippleWake(size=0)

    diamond = VectorPath.polygon((Vec2(0, -1), Vec2(1, 0), Vec2(0, 1), Vec2(-1, 0)))
    wake = StippleWake(
        colors=(Color(242, 236, 226), Color(217, 119, 87)),
        density=1.1,
        spread=1.2,
        lifetime=0.5,
        size=1.1,
        seed=7,
        particle_shape=diamond,
    )
    portable = wake.to_portable()
    assert portable["density"] == 1.1
    assert portable["spread"] == 1.2
    assert portable["lifetime"] == 0.5
    assert portable["seed"] == 7
    assert len(cast(list[int], portable["colors"])) == 2
    assert "particleShape" in portable

    line = LyricSource(
        "l1",
        0.5,
        2.0,
        "AB",
        (
            LyricUnit(0, 1, (LyricSegment(0.5, 1.2, "a"),)),
            LyricUnit(1, 2, (LyricSegment(1.2, 2.0),)),
        ),
    )
    plain = Track(
        (line,),
        rows=1,
        font="DejaVu Sans",
        size=48,
        highlight=WipeHighlight(color=Color(246, 243, 236), front_color=Color(217, 119, 87)),
    )
    with_wake = replace(
        plain,
        highlight=WipeHighlight(
            color=Color(246, 243, 236),
            front_color=Color(217, 119, 87),
            wake=wake,
        ),
    )
    plain_hook = Scene(width=640, height=240, end=2.6).add(plain).compile_hook()
    wake_hook = Scene(width=640, height=240, end=2.6).add(with_wake).compile_hook()
    wake_hook_repeat = Scene(width=640, height=240, end=2.6).add(with_wake).compile_hook()
    assert wake_hook == wake_hook_repeat
    assert wake_hook != plain_hook
    assert b"KARAMASK" in wake_hook


def test_stipple_vignette_validation_and_compilation():
    from kara_templater import Icon, StippleMotif, StippleVignette, VectorPath

    with pytest.raises(ValueError, match="start < end"):
        StippleMotif(Icon("star", 80), 2.0, 2.0)
    with pytest.raises(ValueError, match="at least one motif"):
        StippleVignette(())
    with pytest.raises(ValueError, match="dots"):
        StippleVignette((StippleMotif(Icon("star", 80), 0.0, 1.0),), dots=10)
    with pytest.raises(ValueError, match="ambient_dots"):
        StippleVignette((StippleMotif(Icon("star", 80), 0.0, 1.0),), ambient_dots=999)

    with pytest.raises(ValueError, match="overlap"):
        StippleVignette((StippleMotif(Icon("star", 80), 0, 3), StippleMotif(Icon("star", 80), 1, 2)))

    box = VectorPath.polygon((Vec2(-40, -40), Vec2(40, -40), Vec2(40, 40), Vec2(-40, 40)))
    diamond = VectorPath.polygon((Vec2(0, -1), Vec2(1, 0), Vec2(0, 1), Vec2(-1, 0)))

    vignette = StippleVignette(
        motifs=(
            StippleMotif(Icon("star", 100), 0.0, 1.5, accent=Color(217, 119, 87), accent_shape="named_box"),
            StippleMotif(box, 1.8, 3.2, color=Color(220, 226, 235), accent=Color(130, 165, 184)),
        ),
        position=Vec2(320, 180),
        dots=120,
        ambient_dots=24,
        breath_bpm=110.0,
        particle_shape=diamond,
    )
    scene = Scene(width=640, height=360, end=3.5).register_path("named_box", box).add(vignette)
    hook = scene.compile_hook()
    assert hook == scene.compile_hook()
    assert b"KARAMASK" in hook

    minimal = StippleVignette(
        motifs=(StippleMotif(box, 0.2, 1.2),),
        position=Vec2(320, 180),
        dots=64,
        ambient_dots=0,
        breath_bpm=None,
    )
    assert Scene(width=640, height=360, end=1.5).add(minimal).compile_hook()


def test_stipple_dissolve_validation_and_compilation():
    from kara_templater import StippleDissolve, VectorPath, WipeHighlight

    with pytest.raises(ValueError, match="delay"):
        StippleDissolve(delay=-0.1)
    with pytest.raises(ValueError, match="feather"):
        StippleDissolve(feather=0)
    with pytest.raises(ValueError, match="density"):
        StippleDissolve(density=0)
    with pytest.raises(ValueError, match="spread"):
        StippleDissolve(spread=-1)
    with pytest.raises(ValueError, match="lifetime"):
        StippleDissolve(lifetime=0)
    with pytest.raises(ValueError, match="size"):
        StippleDissolve(size=0)

    with pytest.raises(ValueError, match="delay"):
        StippleDissolve(delay=float("inf"))

    diamond = VectorPath.polygon((Vec2(0, -1), Vec2(1, 0), Vec2(0, 1), Vec2(-1, 0)))
    dissolve = StippleDissolve(
        delay=0.2,
        feather=0.12,
        colors=(Color(246, 243, 236), Color(217, 119, 87)),
        density=1.1,
        drift=Vec2(48.0, -72.0),
        spread=1.0,
        lifetime=1.0,
        size=1.05,
        seed=11,
        include_ruby=True,
        particle_shape=diamond,
    )
    portable = dissolve.to_portable()
    assert portable["delay"] == 0.2
    assert portable["feather"] == 0.12
    assert portable["drift"] == [48.0, -72.0]
    assert portable["includeRuby"] is True
    assert len(cast(list[int], portable["colors"])) == 2
    assert "particleShape" in portable

    line = LyricSource(
        "l1",
        0.5,
        2.0,
        "AB",
        (
            LyricUnit(0, 1, (LyricSegment(0.5, 1.2, "a"),)),
            LyricUnit(1, 2, (LyricSegment(1.2, 2.0),)),
        ),
    )
    plain = Track(
        (line,),
        rows=1,
        font="DejaVu Sans",
        size=48,
        highlight=WipeHighlight(color=Color(246, 243, 236), front_color=Color(217, 119, 87)),
    )
    with_dissolve = replace(
        plain,
        highlight=WipeHighlight(
            color=Color(246, 243, 236),
            front_color=Color(217, 119, 87),
            dissolve=dissolve,
        ),
    )
    no_ruby = replace(
        plain,
        highlight=WipeHighlight(
            color=Color(246, 243, 236),
            front_color=Color(217, 119, 87),
            dissolve=replace(dissolve, include_ruby=False),
        ),
    )
    plain_hook = Scene(width=640, height=240, end=3.2).add(plain).compile_hook()
    dissolve_hook = Scene(width=640, height=240, end=3.2).add(with_dissolve).compile_hook()
    dissolve_hook_repeat = Scene(width=640, height=240, end=3.2).add(with_dissolve).compile_hook()
    no_ruby_hook = Scene(width=640, height=240, end=3.2).add(no_ruby).compile_hook()
    assert dissolve_hook == dissolve_hook_repeat
    assert dissolve_hook != plain_hook
    assert no_ruby_hook != dissolve_hook
    assert b"KARAMASK" in dissolve_hook


def test_keyframe_style_channels_and_skew():
    start = Keyframe(0, skew_y=0.4, fill=Color(12, 34, 56), border=2)
    motion = Motion.from_relative_keyframes(2, start, Keyframe(1), Keyframe(2, border=0))
    layer = cast(Any, motion.to_portable()["layers"])[0]
    assert layer["base"]["skew"] == [0, 0.4]
    mid, end = [c["motion"]["target"] for c in layer["timeline"]["clips"]]
    assert mid["skew"] == [0, 0]
    assert mid["fill"] == end["fill"] == 0x0C2238
    assert mid["border"] == 2 and end["border"] == 0
    assert "outline" not in mid
    assert sample_keyframes(lambda t: start, 0, 1, fps=1).keyframes[0] == start
    with pytest.raises(ValueError, match="first keyframe"):
        Motion((Keyframe(0), Keyframe(1, border=1))).to_portable()
    with pytest.raises(ValueError, match="opaque"):
        Keyframe(0, fill=Color(1, 2, 3, 4))
    with pytest.raises(ValueError, match="nonnegative"):
        Keyframe(0, border=-1)
    with pytest.raises(ValueError, match="finite"):
        Keyframe(0, skew_x=math.nan)
    with pytest.raises(ValueError, match="individual draws"):
        Group((), motion=motion)
