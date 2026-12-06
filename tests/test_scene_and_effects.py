"""Behavioral and wire-format contract tests for Scene, Track, WGSL paint & motion."""

import json
import math
import struct
from pathlib import Path
from typing import Any, Literal, cast

import pytest

from kara_templater import (
    Brush,
    Color,
    Document,
    DrawGradient,
    Extrusion,
    FontSource,
    Glow,
    Gradient,
    Group,
    Keyframe,
    LyricCue,
    LyricSegment,
    LyricSource,
    LyricUnit,
    MaterialClip,
    Motion,
    PaintInput,
    PathDraw,
    Scanline,
    Scene,
    SecondaryOutline,
    ShaderMotion,
    ShaderPaint,
    SwitchHighlight,
    TextDraw,
    Track,
    Transform,
    TransitionPreset,
    Vec2,
    VectorPath,
    WipeHighlight,
    compile_hook,
    em,
    fade_in_out,
    layout_tracks,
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


@pytest.mark.parametrize("kind", ["signal", "wipe", "volume"])
def test_graphic_cue_size_follows_track_font(kind):
    unit = LyricUnit(0, 1, (LyricSegment(3, 4),))
    line = LyricSource("line", 3, 4, "A", (unit,), cues=(LyricCue("start", "pickup"),))
    fixed_size_key = "height" if kind == "volume" else "size"
    for options, height in [({}, 36), ({"sizeRatio": 0.5}, 18), ({"sizeRatio": 0.5, fixed_size_key: 12}, 12)]:
        track = Track(source=(line,), size=36, font="sans-serif", cues={"pickup": {"type": kind, **options}})
        tracks = cast(list[dict[str, Any]], layout_tracks([track])["tracks"])
        cue = tracks[0]["lines"][0]["cuePlan"]["cues"][0]
        assert cue["size"][1] == height


@pytest.mark.parametrize(("size", "border"), [(16, 0), (66, 3), (100, 12)])
def test_wipe_row_spacing_reserves_painted_icons_and_preserves_authored_pitch(size, border):
    line = LyricSource("line", 3, 4, "A", (LyricUnit(0, 1, (LyricSegment(3, 4),)),),
                       cues=(LyricCue("start", "pickup"),))

    def planned(**options):
        preset = {"type": "wipe", "count": 3, **options}
        track = Track(source=(line,), size=size, border=border, font="sans-serif", cues={"pickup": preset})
        tracks = cast(list[dict[str, Any]], layout_tracks([track])["tracks"])
        return tracks[0]["lines"][0]["cuePlan"]["cues"][0]

    for shape in ("circle", "square"):
        cue = planned(shape=shape)
        parts = [part for part in cue["parts"] if not part["after"]]
        positions = [part["rect"][0] for part in parts]
        pitch = positions[1]
        assert positions == [0, pitch, 2 * pitch]
        assert pitch - size - 2 * cue["border"] == pytest.approx(size / 8)
        assert cue["size"] == [positions[-1] + size, size]
        # Both masks use the same row-wide sweep edge in each icon's local coordinates.
        assert all(part["clip"][0][1][0] + x == pytest.approx(parts[0]["clip"][0][1][0])
                   for part, x in zip(parts, positions, strict=True))

    for spacing in (0, 5):
        assert planned(spacing=spacing)["size"] == [3 * size + 2 * spacing, size]
    assert planned(count=1)["size"] == [size, size]
    # Petals already have left and right bearings within their square canvas.
    assert planned(shape="petal")["size"] == [3 * size, size]


def _cue_line(name, start, end, *, marked=True):
    return LyricSource(name, start, end, "A", (LyricUnit(0, 1, (LyricSegment(start, end),)),),
                       cues=(LyricCue("start", "pickup", placement="inline"),) if marked else ())


def _cue_rows(track):
    return cast(list[dict[str, Any]], layout_tracks([track])["tracks"])[0]["lines"]


@pytest.mark.parametrize(("options", "lamp_end_times"), [
    ({}, [2, 3, 4]),
    ({"direction": "left_to_right"}, [2, 3, 4]),
    ({"direction": "right_to_left"}, [4, 3, 2]),
])
def test_signal_cue_extinguishes_lamps_in_the_configured_order(options, lamp_end_times):
    track = Track(source=(_cue_line("line", 4, 5),), font="sans-serif",
                  cues={"pickup": {"type": "signal", "edgeBrightness": 0, **options}})
    cue = _cue_rows(track)[0]["cuePlan"]["cues"][0]
    lamps = sorted(cue["parts"], key=lambda part: part["rect"][0])
    assert [lamp["lifetime"][1] for lamp in lamps] == lamp_end_times


@pytest.mark.parametrize("kind", ["signal", "text", "bars", "volume", "wipe"])
def test_countdown_waits_with_the_row_then_finishes_on_the_first_note(kind):
    preset = {"type": kind, "steps": 4, "step_duration_hint": 0.3}
    track = Track(source=(_cue_line("line", 6, 7),), font="sans-serif",
                  bpm=120, preview=3, cues={"pickup": preset})
    row = _cue_rows(track)[0]
    cue = row["cuePlan"]["cues"][0]
    assert cue["lifetime"] == [row["display"][0], 6]
    assert cue["lifetime"][0] == 3
    assert cue["countdownStart"] == 5
    assert min(p["lifetime"][0] for p in cue["parts"]) == 3
    assert max(p["lifetime"][1] for p in cue["parts"]) == 6
    if kind == "text":
        assert [p["symbol"]["label"][0] for p in cue["parts"]] == ["4", "3", "2", "1"]
        assert [p["lifetime"][1] for p in cue["parts"]] == [5.25, 5.5, 5.75, 6]
    if kind == "wipe":
        assert len(cue["parts"]) == 8
        assert all(p["clip"][0][0] == 2 for p in cue["parts"])
    if kind == "volume":
        assert len(cue["flashes"]) == 2 * (4 - 1)
    assert b"//!HOOK MAIN" in Scene(width=1280, height=720).add(track).compile_hook()


@pytest.mark.parametrize(("bpm", "hint", "expected"),
                         [(None, 0.31, 0.31), (120, 0.375, 0.25), (120, 0.032, 0.03125),
                          (120, 1.7, 2), (140, 0.5, 60 / 140)])
def test_step_duration_is_exact_or_the_nearest_dyadic_beat(bpm, hint, expected):
    track = Track(source=(_cue_line("line", 8, 9),), font="sans-serif", bpm=bpm,
                  cues={"pickup": {"type": "bars", "steps": 3, "step_duration_hint": hint}})
    assert _cue_rows(track)[0]["cuePlan"]["cues"][0]["countdownStart"] == pytest.approx(8 - 3 * expected)


def test_short_gap_omits_whole_countdown_and_its_inline_space():
    from dataclasses import replace

    track = Track(source=(_cue_line("early", 0.25, 1), _cue_line("short", 2, 3), _cue_line("fits", 6, 7)),
                  font="sans-serif", cues={"pickup": {"type": "text"}})
    early, short, fits = _cue_rows(track)
    clean = replace(track, source=tuple(replace(line, cues=()) for line in cast(tuple[LyricSource, ...], track.source)))
    for row, unmarked in zip((early, short), _cue_rows(clean)[:2], strict=True):
        assert not row.get("cuePlan", {}).get("cues")
        assert row["layout"]["body"] == unmarked["layout"]["body"]
    assert fits["cuePlan"]["cues"][0]["countdownStart"] == 3


@pytest.mark.parametrize("options", [{"steps": 0}, {"steps": -1}, {"steps": 1.5},
                                     {"step_duration_hint": 0}, {"duration": 1}, {"lead": 1}])
def test_invalid_countdown_configuration_raises(options):
    track = Track(source=(_cue_line("line", 4, 5),), font="sans-serif",
                  cues={"pickup": {"type": "signal", **options}})
    with pytest.raises(ValueError):
        _cue_rows(track)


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
    layout = layout_tracks([Track(source=doc_r, font="sans-serif", highlight=SwitchHighlight(color=Color.hex("#38bdf8")))])
    assert len(cast(list[object], cast(list[dict[str, object]], layout["tracks"])[0]["lines"])) >= 1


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


def test_transform_resource_cost_and_contour_validation(tmp_path: Path):
    circle = VectorPath.circle(60)
    square = VectorPath.rectangle(90, 90)
    sizes = []
    for duration, fps in ((1, 24), (120, 120)):
        # A registered path can also use the inline path naming prefix.
        scene = Scene(width=320, height=180, fps=fps).register_path("__path_0", square)
        scene.add(Transform(circle, "__path_0", 0, duration, position=Vec2(160, 90)))
        with scene.prepare() as prepared:
            out = prepared.export_resources(tmp_path / str(fps), start=0, end=duration)
        metadata = json.loads((out / "textures.json").read_text())
        assert metadata["KARAMASK"] == [2048, 1]
        assert not any((out / "KARAMASK.bin").read_bytes())
        sizes.append(metadata["KARADATA"])
    assert sizes[0] == sizes[1]

    for target, reason in (
        (VectorPath.polygon([(0, 0), (1, 0)], closed=False), "closed contours"),
        ("missing", "unknown transform path"),
    ):
        with pytest.raises(ValueError, match=reason):
            Scene().add(Transform(circle, target, 0, 1)).compile_hook()


def test_font_outline_transform_handles_different_contour_counts():
    face = FontSource.load(Path(__file__).parent / "fonts" / "DejaVuSans.ttf")
    first = VectorPath.from_text("I", face, size=80)
    last = VectorPath.from_text("B", face, size=80)
    assert len(first.contours) == 1 and len(last.contours) == 3
    assert any(len(s) == 6 for c in last.contours for s in c.segments)
    assert b"//!HOOK MAIN" in Scene().add(Transform(first, last, 0, 1)).compile_hook()


def test_section_row_morphs_use_one_window_and_keep_boundary_transitions():
    def lyric(name: str, start: float, end: float, chapter: str) -> LyricSource:
        unit = LyricUnit(0, 1, (LyricSegment(start, end, "a"),))
        return LyricSource(name, start, end, "A", (unit,), chapter=chapter)

    sources = (
        lyric("a", 2, 3, "verse"), lyric("b", 3, 4, "verse"),
        lyric("c", 4, 5, "verse"), lyric("d", 5, 6, "verse"),
        lyric("e", 7, 8, "verse"), lyric("solo", 10.5, 11.5, "bridge"),
        lyric("after-rest", 20, 21, "bridge"),
    )
    preset = TransitionPreset(enter="fade", exit="fade", enter_duration=1, exit_duration=1, morph=0.35)
    scene = Scene().add(Track(source=sources, rows=2, tail=0, preview=0, transitions=preset))
    layout = cast(list[dict[str, Any]], scene.layout()["tracks"])[0]
    pairs = {(m["source"], m["target"]): m["window"] for m in layout["morphs"]}
    assert set(pairs) == {("a", "c"), ("b", "d"), ("c", "e")}
    rows = {line["id"]: line for line in layout["lines"]}
    for (first, following), (start, end) in pairs.items():
        assert rows[first]["display"][1] == start
        assert rows[following]["display"][0] == end
        assert end - start == pytest.approx(0.35)
        assert end == rows[following]["timing"][0]
    assert rows["a"]["display"][0] <= 1
    assert rows["d"]["display"][1] >= 7
    assert rows["solo"]["display"] == pytest.approx([9.5, 12.5])


@pytest.mark.parametrize("room", [0.0, 0.125, 1.0])
def test_row_morph_protects_singing_before_preview(room: float):
    def lyric(name: str, start: float, end: float) -> LyricSource:
        return LyricSource(name, start, end, "A", (LyricUnit(0, 1, (LyricSegment(start, end),)),))

    track = Track(
        source=(lyric("a", 2, 3), lyric("b", 3 + room, 5)),
        rows=1, preview=5, transitions=TransitionPreset(morph=0.35),
    )
    scene = Scene().add(track)
    layout = cast(list[dict[str, Any]], scene.layout()["tracks"])[0]
    assert layout["morphs"][0]["window"] == pytest.approx([3, 3 + min(0.35, room)])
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


def test_rotating_lyric_fragments_and_zoom_stay_in_the_lyric_tiles():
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
        motion=Motion((Keyframe(0), Keyframe(0.3, y=-10), Keyframe(0.4))),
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
    assert b"bool useFixed=0==1" in hook
    assert b"#if 0\nstruct KaraPose" in hook


def test_single_line_page_previews_in_the_upper_row_and_stays_centered():
    source = tuple(
        LyricSource(text, start, end, text, (LyricUnit(0, len(text), (LyricSegment(start, end),)),))
        for text, start, end in (("First", 2.0, 3.0), ("Second", 4.0, 7.0), ("Next", 7.4, 8.4))
    )
    scene = Scene().add(Track(source=source, rows=2, anchor="center", font="DejaVu Sans", preview=1.35))
    lines = cast(list[dict[str, Any]], scene.layout()["tracks"])[0]["lines"]

    assert [line["row"] for line in lines] == [0, 1, 0]
    previous, following = lines[1:]
    assert following["display"][0] == pytest.approx(7.4 - 1.35)
    assert following["display"][0] < previous["timing"][1]
    left, _, width, _ = following["layout"]["bounds"]
    assert following["position"][0] + left + width / 2 == pytest.approx(scene.width / 2)


def test_row_offsets_follow_assigned_rows_and_continuous_bottom_alignment():
    from dataclasses import replace

    from kara_templater import Rect

    source = tuple(
        LyricSource(str(i), i + 2, i + 2.5, word, (LyricUnit(0, len(word), (LyricSegment(i + 2, i + 2.5),)),))
        for i, word in enumerate(("Ab", "gy"))
    )
    track = Track(source=source, rows=2, font="DejaVu Sans", region=Rect(20, 60, 800, 320))

    def positions(item):
        return cast(list[dict[str, Any]], Scene().add(item).layout()["tracks"])[0]["lines"]

    offsets = (Vec2(-3, 7), Vec2(11, -19))
    for before, after in zip(positions(track), positions(replace(track, row_offsets=offsets)), strict=True):
        x, y = before["position"]
        delta = offsets[before["row"]]
        assert after["position"] == pytest.approx([x + delta.x, y + delta.y])
    lines = positions(replace(track, row_policy="available", bottom_align_rows=True, row_gap=100))
    for line, bottom in zip(lines, (280, 380), strict=True):
        _, top, _, height = line["layout"]["bounds"]
        assert line["position"][1] + top + height == pytest.approx(bottom)
    with pytest.raises(ValueError, match="continuous row rotation"):
        positions(replace(track, bottom_align_rows=True))


def test_registered_signal_path_is_scaled_and_uses_the_authored_geometry():
    unit = LyricUnit(0, 1, (LyricSegment(3, 4),))
    source = LyricSource("line", 3, 4, "A", (unit,), cues=(LyricCue("start", "pickup"),))

    def make_scene(size):
        cue = {"type": "signal", "steps": 2, "shape": "custom", "path": "stamp", "size": size}
        return Scene().add(Track(source=(source,), font="DejaVu Sans", cues={"pickup": cue}))

    scene = make_scene(24)
    with pytest.raises(ValueError, match="unknown signal path"):
        scene.compile_hook()
    triangle = VectorPath.polygon(((0, 0), (1, 0), (0, 1)))
    scene.register_path("stamp", triangle)
    first = scene.compile_hook()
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
    with pytest.raises(ValueError, match="replace output.sungAccents with output.effects"):
        compile_hook(raw)
