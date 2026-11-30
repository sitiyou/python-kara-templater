"""The delivery contract is FFmpeg alone, including a precise first/last frame."""

import json
import shutil
import subprocess
from array import array
from dataclasses import replace
from math import radians, tan

import pytest

from kara_templater import (
    WHITE,
    Color,
    Contour,
    Document,
    DriftOut,
    Extrusion,
    Lifetime,
    Line,
    LineSegment,
    MaterialClip,
    MaterialEffect,
    ObjectGroup,
    PathObject,
    ProgressCurve,
    RectangleClip,
    RectangleKeyframes,
    ScalePulse,
    Scene,
    SceneCompileError,
    StateFunction,
    Style,
    TextObject,
    Vec2,
    VectorPath,
    VisualState,
    ease_in,
)
from kara_templater._cli_preset import preset_scene
from kara_templater._raster import rasterize
from kara_templater.lyrics.materials import _GlowMix
from kara_templater.paint_fields import _PaintTrack


def test_overlay_bounds_include_disjoint_objects_across_the_song(tmp_path):
    scene = Scene(Document.create(width=640, height=640))
    for i, x in enumerate((140, 332)):
        scene.add(PathObject(
            id=str(i), path=VectorPath.rectangle(10, 10), lifetime=Lifetime(i, i + 1),
            state=VisualState(position=Vec2(x, 140)),
        ))
    path = tmp_path / "scene.hook"
    scene.export(path)
    assert "//!PARAM OVERLAY_LEFT" not in path.read_text()
    scene.export(path, overlay=True)
    hook = path.read_text()
    for name, expected in (("LEFT", .2), ("TOP", .2), ("RIGHT", .6), ("BOTTOM", .3)):
        value = hook.split(f"//!PARAM OVERLAY_{name}\n//!TYPE DYNAMIC float\n")[1].splitlines()[0]
        assert float(value) == pytest.approx(expected)


def test_custom_shader_motion_without_analytic_bounds_covers_every_tile(tmp_path):
    from kara_templater import ShaderMotion
    from kara_templater.output.hook.export import _TILE

    width, height = 6 * _TILE, 4 * _TILE
    motion = ShaderMotion(
        lambda base, p: replace(base, position=base.position + Vec2(300 * p, 0)),
        frozenset({"position"}),
        "pos.x+=300.*p;",
    )
    scene = Scene(Document.create(width=width, height=height)).add(PathObject(
        id="moving", path=VectorPath.rectangle(10, 10), lifetime=Lifetime(0, 2),
        state=VisualState(position=Vec2(10, 20)),
    ).animate(motion, duration=2))
    directory = tmp_path / "resources"
    scene.export_resources(directory, fps=30)

    data = array("f")
    data.frombytes((directory / "KARADATA.bin").read_bytes())
    tracks = int(data[6])
    occupied = {}
    for tile, ref in enumerate(data[tracks:tracks + 24]):
        if ref < 0:
            continue
        index = int(ref)
        occupied[tile] = tuple(
            (int(data[index + 1 + 2 * key]), data[index + 2 + 2 * key] >= 0)
            for key in range(int(data[index]))
        )
    assert occupied == dict.fromkeys(range(24), ((0, True),))


@pytest.mark.parametrize(
    ("size", "copies", "diagnostic"),
    [(640, 129, "per-pixel draw candidates"), (16, 1025, "tile (0, 0)")],
)
def test_hook_rejects_excessive_fragment_work_before_writing(tmp_path, size, copies, diagnostic):
    scene = Scene(Document.create(width=640, height=360))
    path = VectorPath.rectangle(size, size)
    for index in range(copies):
        scene.add(PathObject(id=f"layer:{index}", path=path, lifetime=Lifetime(2, 3)))

    hook = tmp_path / "scene.hook"
    hook.write_text("previous export")
    with pytest.raises(SceneCompileError, match="Hook GPU work budget exceeded at 2s") as standalone:
        scene.export(hook, fps=30, start=1, duration=2)
    assert diagnostic in str(standalone.value)
    assert hook.read_text() == "previous export"

    resources = tmp_path / "resources"
    with pytest.raises(SceneCompileError, match="Hook GPU work budget exceeded at 2s"):
        scene.export_resources(resources, fps=30, start=1, duration=2)
    assert not resources.exists()


def test_large_hook_record_and_curve_addresses_survive_float32_storage():
    from kara_templater._core import RecordTable

    base = 2**24 + 1
    table = RecordTable(base)
    curve = table.add((0.0, 0.5, 1.0))
    references = table.add((curve, 4 + curve, -4 - curve))
    values = array("f")
    values.frombytes(table.records())
    direct, samples, knots = values[references - base : references - base + 3]
    assert direct == samples - 4 == -4 - knots == curve
    assert list(values[curve - base : curve - base + 3]) == [0.0, 0.5, 1.0]
    assert table.add((0.0, 0.5, 1.0)) == curve


def test_hook_keeps_fixed_border_under_inherited_scale_and_a_pulse(tmp_path, vulkan):
    scene = Scene(Document.create(width=128, height=96))
    for scaled, y in ((False, 12), (True, 56)):
        drawing = PathObject(
            id=f"outline-{y}",
            path=VectorPath.rectangle(16, 12),
            lifetime=Lifetime(0, 1),
            filled=False,
            scale_border=scaled,
            state=VisualState(border=3, outline=Color(255, 255, 255)),
        ).animate(ScalePulse(peak=2, peak_at=0.5), duration=1)
        scene.add(ObjectGroup(
            id=f"group-{y}", children=(drawing,), lifetime=Lifetime(0, 1),
            state=VisualState(position=Vec2(66, y), scale=Vec2(0.5, 1.5)),
        ))
    scene.export(tmp_path / "outline.hook", fps=2)
    frames = subprocess.check_output(
        [
            "ffmpeg", "-v", "error", "-init_hw_device", "vulkan=vk", "-f", "lavfi",
            "-i", "color=black:s=128x96:r=2:d=1", "-vf",
            "libplacebo=custom_shader_path=outline.hook:format=rgb24",
            "-threads", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
        ],
        cwd=tmp_path,
    )

    def pixel(frame, x, y):
        return frames[((frame * 96 + y) * 128 + x) * 3]

    for frame in range(2):
        assert pixel(frame, 63, 20) > 250
        assert pixel(frame, 62, 20) < 5
    assert pixel(0, 63, 64) < 5
    assert pixel(1, 63, 64) > 250


def _export_resolved(scene, path, *, fps=60, start=0, duration=None, resources=False, source_fps=None):
    from kara_templater.output.hook.draws import HookDrawResolver
    from kara_templater.output.hook.export import export_continuous_hook

    export_continuous_hook(HookDrawResolver(scene), path, start, duration, resources=resources,
                           source_fps=source_fps or fps, callback_fps=fps)


def _render_hook(scene, directory, *, fps=2, background="black", duration=1, resolved=False):
    if resolved:
        _export_resolved(scene, directory / "test.hook", fps=fps, duration=duration)
    else:
        scene.export(directory / "test.hook", fps=fps, duration=duration)
    return subprocess.check_output(
        [
            "ffmpeg", "-v", "error", "-init_hw_device", "vulkan=vk", "-f", "lavfi",
            "-i", f"color={background}:s=160x120:r={fps}:d={duration}", "-vf",
            "libplacebo=dithering=none:custom_shader_path=test.hook:format=rgb24",
            "-threads", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
        ],
        cwd=directory,
    )


def test_material_order_matches_reference_on_overlapping_translucent_glyphs(tmp_path, vulkan):
    class Red(MaterialEffect):
        wgsl = """
fn shade(ink: vec4<f32>, context: KaraPaintContext) -> vec4<f32> {
    return vec4<f32>(1.0, 0.0, 0.0, ink.a);
}
"""

    class Dim(MaterialEffect):
        wgsl = """
fn shade(ink: vec4<f32>, context: KaraPaintContext) -> vec4<f32> {
    return vec4<f32>(ink.rgb * 128.0 / 255.0, ink.a);
}
"""

    def render(fill, *materials):
        scene = Scene(Document.create(width=160, height=120))
        for index, (position, color, opacity) in enumerate((
            (Vec2(30, 25), Color(0, 255, 0), 0.5),
            (Vec2(47, 25), fill, 0.5),
        )):
            scene.add(TextObject(
                id=f"glyph-{index}", text="H", font_size=64, layer=index, lifetime=Lifetime(0, 1),
                state=VisualState(position=position, fill=color, opacity=opacity),
                material_effects=tuple(MaterialClip(effect=m) for m in materials) if index else (),
            ))
        return _render_hook(scene, tmp_path, fps=1)

    dim_red = render(Color(0, 0, 0), Red(), Dim())
    red = render(Color(0, 0, 0), Dim(), Red())
    assert dim_red == render(Color(128, 0, 0))
    assert red == render(Color(255, 0, 0))
    assert any(r > 40 and g > 40 for r, g in zip(red[::3], red[1::3], strict=True))


def test_repeated_placements_share_draw_records_across_parallel_export(tmp_path, monkeypatch):
    from kara_templater.output.hook import parallel

    if parallel.compiler_workers(2) < 2:
        pytest.skip("requires the single-threaded Linux compiler with two CPUs")
    scene = Scene(Document.create(width=640, height=360))
    path = VectorPath.rectangle(8, 8)
    for index in range(1600):
        start = index / 12
        scene.add(PathObject(id=str(index), path=path, lifetime=Lifetime(start, start + 0.5),
                             state=VisualState(position=Vec2(64 + index % 500, 100))))
    sizes = []
    for workers in (5, 1):
        monkeypatch.setattr(parallel, "compiler_workers", lambda _, count=workers: count)
        output = tmp_path / str(workers)
        _export_resolved(scene, output, resources=True)
        sizes.append((output / "KARADATA.bin").stat().st_size)
    assert sizes[0] == sizes[1]


def test_partitioned_glyphs_composite_like_serial_with_overlapping_motion_and_paint(tmp_path, vulkan, monkeypatch):
    import os
    import sys

    from kara_templater.output.hook import parallel

    if sys.platform != "linux" or len(os.listdir("/proc/self/task")) != 1:
        pytest.skip("requires the single-threaded Linux compiler")
    scene = Scene(Document.create(width=160, height=120))
    class Red(MaterialEffect):
        wgsl = """
fn shade(ink: vec4<f32>, context: KaraPaintContext) -> vec4<f32> {
    return vec4<f32>(1.0, 0.0, 0.0, ink.a);
}
"""
    for index, letter in enumerate("HGJK"):
        scene.add(TextObject(
            id=letter, text=letter, font_size=40, lifetime=Lifetime(0, 1),
            state=VisualState(position=Vec2(30 + 12 * index, 20), opacity=0.7),
            material_effects=(MaterialClip(effect=Red()),) if index >= 2 else (),
        ).animate(ScalePulse(peak=1.2), duration=1))
    serial = _render_hook(scene, tmp_path, fps=4)

    def partition(frames, clock, sample, callback_fps):
        linked = parallel._lower_partitioned(frames, clock, callback_fps, 2)
        assert linked is not None and len(linked[2]) == 2
        return linked

    monkeypatch.setattr(parallel, "lower_song", partition)
    actual = _render_hook(scene, tmp_path, fps=4, resolved=True)
    assert any(serial)
    assert max(abs(a - b) for a, b in zip(actual, serial, strict=True)) <= 1


def test_two_color_glow_does_not_mix_rgb_from_an_invisible_side(tmp_path, vulkan):
    before, after = Color(0, 0, 255), Color(255, 0, 0)
    glow = _GlowMix(
        _PaintTrack(((0, 35), (1, 35))), Vec2(1, 0), 0, 5, before, after, Vec2(0, 1),
    )
    scene = Scene(Document.create(width=160, height=120)).add(
        PathObject(
            id="halo", path=VectorPath.rectangle(70, 40), filled=False,
            lifetime=Lifetime(0, 1), material_effects=(MaterialClip(effect=glow, target="outline"),),
            state=VisualState(position=Vec2(35, 40), outline=after, border=4, blur=5),
        ),
    )
    frame = _render_hook(scene, tmp_path, fps=1)

    def pixel(x, y):
        offset = (160 * y + x) * 3
        return tuple(frame[offset:offset + 3])

    assert pixel(50, 60)[0] > 240
    assert 75 < pixel(70, 60)[0] < 180
    assert pixel(90, 60)[0] < 5
    assert max(frame[2::3]) < 5


@pytest.mark.parametrize("filled", [False, True])
def test_hook_blurred_fixed_border_is_continuous_near_unit_scale(tmp_path, vulkan, filled):
    scene = Scene(Document.create(width=160, height=120)).add(
        TextObject(
            id="blurred", text="A", font_size=52, filled=filled, lifetime=Lifetime(0, 1),
            state=VisualState(position=Vec2(55, 25), fill=Color(0, 0, 0), outline=WHITE,
                              border=6, blur=8),
        ).animate(ScalePulse(peak=1.001, peak_at=0.5), duration=1)
    )
    pixels = _render_hook(scene, tmp_path)[::3]
    first, second = pixels[:160 * 120], pixels[160 * 120:]
    assert max(first) > 50
    assert sum(10 < value < 40 for value in first) > 200
    assert max(abs(a - b) for a, b in zip(first, second, strict=True)) <= 5


def test_hook_fixed_outline_closes_drawing_contours(tmp_path, vulkan):
    contour = Contour(Vec2(), (LineSegment(Vec2(20, 0)), LineSegment(Vec2(20, 20))), closed=False)
    scene = Scene(Document.create(width=160, height=120)).add(
        PathObject(
            id="open-contour", path=VectorPath((contour,)), filled=False, lifetime=Lifetime(0, 1),
            state=VisualState(position=Vec2(42, 24), scale=Vec2(2, 2), outline=WHITE, border=3),
        )
    )
    pixels = _render_hook(scene, tmp_path)[::3]
    assert pixels[44 * 160 + 60] > 200
    assert pixels[44 * 160 + 55] < 5


def test_preset_preserves_face_and_shadow_alpha_through_highlight_and_fades(tmp_path, vulkan):
    document = Document.create(
        width=160, height=120,
        styles=(Style(fontname="DejaVu Sans", fontsize=32, outline=0, shadow=18),),
    )
    document.styles["Default"].fields.update(
        PrimaryColour="&H800000FF", SecondaryColour="&HC00000FF", BackColour="&H80000000",
    )
    document.records.append(Line(text=r"{\k150}A", start_time=500, end_time=2000))
    scene = preset_scene(
        document, owner="test", before=None, after=None, pulse="none", fade_in=0.25,
        fade_out=0.5, preview=0.5, tail=0, styles=None,
    )
    hook = _render_hook(scene, tmp_path, fps=8, background="white", duration=2.5)
    rendered_ass = scene.ass.compile().document.dumps()
    frame_size = 160 * 120 * 3
    for frame, face_alpha, shadow_alpha in ((1, 32, 64), (2, 63, 127), (6, 127, 127), (18, 64, 64)):
        rgba = rasterize(rendered_ass, frame * 125, (160, 120)).rgba
        red, green, alpha = rgba[::4], rgba[1::4], rgba[3::4]
        assert max(a for r, g, a in zip(red, green, alpha, strict=True) if r > g) == pytest.approx(face_alpha, abs=2)
        assert max(a for r, a in zip(red, alpha, strict=True) if r == 0) == pytest.approx(shadow_alpha, abs=2)
        rgb = hook[frame * frame_size:(frame + 1) * frame_size]
        red, green = rgb[::3], rgb[1::3]
        assert max(r - g for r, g in zip(red, green, strict=True)) == pytest.approx(face_alpha, abs=3)
        assert max(255 - r for r, g in zip(red, green, strict=True) if r == g) == pytest.approx(shadow_alpha, abs=3)


@pytest.fixture
def vulkan():
    if not shutil.which("ffmpeg"):
        pytest.skip("FFmpeg unavailable")
    probe = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-init_hw_device",
            "vulkan=vk",
            "-f",
            "lavfi",
            "-i",
            "color=s=32x32",
            "-vf",
            "libplacebo",
            "-frames:v",
            "1",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
    )
    if probe.returncode:
        pytest.skip("FFmpeg/libplacebo with Vulkan unavailable")


def test_exported_hook_uses_constant_rate_frame_counter_when_pts_is_absent(tmp_path, vulkan):
    doc = Document.create(width=32, height=32)
    scene = Scene(doc).add(
        PathObject(
            id="rectangle",
            path=VectorPath.rectangle(12, 12),
            lifetime=Lifetime(1.1, 1.2),
            state=VisualState(position=Vec2(4, 4), fill=Color(255, 0, 0), border=0),
        )
    )
    hook = tmp_path / "test.hook"
    scene.export(hook, start=1, duration=0.3, fps=10)
    frames = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-init_hw_device",
            "vulkan=vk",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=32x32:r=10:d=0.4",
            "-vf",
            "libplacebo=custom_shader_path=test.hook",
            "-c:v",
            "rawvideo",
            "-threads",
            "1",
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
            "-",
        ],
        cwd=tmp_path,
    )
    offset = (8 * 32 + 8) * 3
    assert len(frames) == 4 * 32 * 32 * 3
    assert [frames[offset + i * 32 * 32 * 3] > 200 for i in range(4)] == [
        False,
        True,
        False,
        False,
    ]
    assert frames[32 * 32 * 3 + offset + 1] < 30
    assert frames[32 * 32 * 3] < 30


@pytest.mark.parametrize("options", [{"fps": 0}, {"start": -0.007}, {"duration": 0}])
def test_invalid_export_preserves_existing_file(tmp_path, options):
    output = tmp_path / "song.hook"
    output.write_bytes(b"previous")
    scene = Scene(Document.create(width=32, height=32)).add(PathObject(
        id="box", lifetime=Lifetime(0, 1), path=VectorPath.rectangle(8, 8),
    ))
    with pytest.raises(ValueError):
        scene.export(output, **options)
    assert output.read_bytes() == b"previous"


@pytest.mark.parametrize(
    "rate", [
        ProgressCurve(((0, 0), (0.25, 0.77), (1, 1))).at,
        ProgressCurve.cubic_bezier(.17, .17, 0, 1).at,
        ease_in,
    ]
)
def test_parametric_motion_matches_the_scene_evaluator(
    tmp_path, vulkan, rate, monkeypatch
):
    from kara_templater.output.hook.draws import HookDrawResolver

    def build(sampled):
        shape = PathObject(
            id="shape",
            path=VectorPath.rectangle(28, 24),
            lifetime=Lifetime(0, 2),
            state=VisualState(position=Vec2(119, 3), fill=Color(240, 60, 40), border=2),
            clip=RectangleClip(
                0,
                0,
                28,
                24,
                space="local",
                deform=RectangleKeyframes(
                    (
                        (0, (0, 0, 3, 24)),
                        (0.5, (0, 0, 28, 24)),
                        (0.5, (0, 0, 18, 24)),
                        (1, (0, 0, 28, 24)),
                    )
                ),
            ),
        )
        for at, duration, motion in (
            (0, 0.7, ScalePulse(peak=1.4, peak_at=0.33, pivot=Vec2(8, 8), rate=rate)),
            (0.85, 0.9, DriftOut(offset=Vec2(-22, 3), scale=0.7, rate=rate)),
        ):
            shape = shape.animate(
                StateFunction(motion.sample, motion.channels) if sampled else motion,
                at=at,
                duration=duration,
            )
        return Scene(Document.create(width=160, height=32)).add(
            shape,
            replace(
                shape,
                id="second",
                layer=1,
                state=replace(shape.state, position=Vec2(8, 3)),
            ),
        )

    def render(name):
        return subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-init_hw_device",
                "vulkan=vk",
                "-f",
                "lavfi",
                "-i",
                "color=black:s=160x32:r=20:d=2",
                "-vf",
                f"libplacebo=dithering=none:custom_shader_path={name}.hook",
                "-pix_fmt",
                "rgb24",
                "-threads",
                "1",
                "-f",
                "rawvideo",
                "-",
            ],
            cwd=tmp_path,
        )

    from kara_templater.output.hook import export as hook
    from kara_templater.output.hook.motion import DrawSpan

    def oracle(frames, leaf, first, stop, *, visible=None, callback_fps=None, cache=None):
        fps = 20
        for index in range(round(first * fps), round(stop * fps)):
            if leaf.start <= index / fps < leaf.end:
                draw = frames.draw_at(leaf, index / fps)
                if draw is not None:
                    yield DrawSpan(index / fps, (index + 1) / fps, draw)

    with monkeypatch.context() as reference:
        reference.setattr(hook, "continuous_draw_spans", oracle)
        _export_resolved(build(True), tmp_path / "sampled.hook", fps=20)

    def forbid_full_draw(*args):
        pytest.fail("ordinary motion unexpectedly sampled a full draw")

    monkeypatch.setattr(HookDrawResolver, "draw_at", forbid_full_draw)
    build(False).export(tmp_path / "parametric.hook", fps=20)
    expected, actual = render("sampled"), render("parametric")
    assert max(actual) > 200
    assert max(abs(x - y) for x, y in zip(actual, expected, strict=True)) <= 4


@pytest.mark.parametrize(("core", "gradient", "reverse"), [(None, False, False), (Color(255, 255, 0), False, False), (None, True, False), (None, True, True)])
def test_feather_mixes_ink_inside_glyph_coverage(tmp_path, vulkan, core, gradient, reverse):
    from kara_templater import ColorRamp, ColorStop, LinearGradient
    from kara_templater.lyrics.highlights import _FeatheredWipeClip

    before = Color(20, 30, 210)
    after = Color(220, 40, 20)
    base = LinearGradient(axis="y", space="local", fill=ColorRamp((
        ColorStop(0, before), ColorStop(18, Color(20, 230, 210)),
    ))) if gradient else None
    shape = PathObject(
        id="base",
        material=base,
        path=VectorPath.rectangle(32, 18),
        lifetime=Lifetime(0, 1),
        state=VisualState(position=Vec2(8, 6), fill=before, border=0),
    )
    front = replace(
        shape,
        id="highlight",
        material=None,
        state=replace(shape.state, fill=after),
        clip=(
            _FeatheredWipeClip(
                8 if reverse else -100,
                -100,
                100 if reverse else 24,
                100,
                space="local",
                width=16,
                before_fill=before,
                before_outline=before,
                before_gradient=base,
                front_color=core,
            )
        ),
    )
    scene = Scene(Document.create(width=48, height=32)).add(shape, front)
    scene.export(tmp_path / "edge.hook", fps=10)
    data = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-init_hw_device",
            "vulkan=vk",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=48x32:r=10",
            "-vf",
            "libplacebo=custom_shader_path=edge.hook",
            "-frames:v",
            "1",
            "-threads",
            "1",
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
            "-",
        ],
        cwd=tmp_path,
    )

    def rgb(x, y):
        if reverse:
            x = 47 - x
        i = (48 * y + x) * 3
        return tuple(data[i : i + 3])

    red = [rgb(x, 15)[0] for x in (13, 20, 24, 28, 35)]
    if core is None:
        assert all(a > b + 8 for a, b in zip(red, red[1:], strict=False))
    else:
        assert rgb(27, 15)[1] > 200
        assert max(rgb(x, 15)[1] for x in (13, 35)) < 75
    if gradient:
        # Just inside the feather, the incoming ramp still varies with local y.
        assert rgb(30, 21)[1] > rgb(30, 8)[1] + 90
        assert abs(rgb(30, 21)[1] - rgb(36, 21)[1]) < 15
    assert max(rgb(24, 2)) < 10


@pytest.mark.parametrize("portable", [False, True])
def test_contour_stroke_changes_width_around_both_sides_of_path(tmp_path, vulkan, portable):
    from kara_templater import ShaderMotion, compile_scene_hook
    from kara_templater._contour_stroke import contour_stroke

    path = VectorPath.rectangle(16, 16)
    node = PathObject(
        id="flash",
        path=path,
        lifetime=Lifetime(0, 1),
        state=VisualState(position=Vec2(8, 8), outline=Color(255, 255, 255)),
        filled=False,
        shader_paint=contour_stroke(path, 4),
    ).animate(
        ShaderMotion(
            lambda base, p: replace(base, border=4 * (1 - p)),
            frozenset({"border"}),
            "pen=4.*(1.-p);",
        ),
        duration=1,
    )
    scene = Scene(Document.create(width=32, height=32)).add(node)
    if portable:
        (tmp_path / "stroke.hook").write_bytes(compile_scene_hook(scene.to_portable(fps=4)))
    else:
        scene.export(tmp_path / "stroke.hook", fps=4)
    pixels = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-init_hw_device",
            "vulkan=vk",
            "-f",
            "lavfi",
            "-i",
            "color=black:s=32x32:r=4:d=1",
            "-vf",
            "libplacebo=dithering=none:custom_shader_path=stroke.hook",
            "-threads",
            "1",
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
            "-",
        ],
        cwd=tmp_path,
    )

    def red(frame, x):
        return pixels[(frame * 32 * 32 + 16 * 32 + x) * 3]

    for x in (5, 10):
        assert red(0, x) > 240
        assert red(3, x) < 12
    assert red(3, 7) > 240
    assert red(0, 16) < 12


def test_binary_preview_resources_match_standalone_hook(tmp_path):
    import hashlib
    import json

    scene = Scene(Document.create(width=32, height=32)).add(
        PathObject(id="box", path=VectorPath.rectangle(12, 12), lifetime=Lifetime(0, 2))
    )
    hook, directory = tmp_path / "test.hook", tmp_path / "resources"
    scene.export(hook, start=0.5, duration=1, fps=30)
    scene.export_resources(directory, start=0.5, duration=1, fps=30)
    mask, commands, shader = hook.read_text().split("\n\n", 2)
    metadata = json.loads((directory / "textures.json").read_text())
    assert metadata["time"] == {"version": 1, "start": .5, "end": 1.5}
    for block, name in ((mask, "KARAMASK"), (commands, "KARADATA")):
        payload = (directory / (name + ".bin")).read_bytes()
        assert payload == bytes.fromhex(block.splitlines()[-1])
        assert metadata["hashes"][name] == hashlib.sha256(payload).hexdigest()
        assert metadata[name] == list(map(int, block.splitlines()[1].split()[1:]))
    assert (
        shader.split("//!BIND KARADATA\n")[1] == (directory / "scene.frag").read_text()
    )


def test_prepared_hook_reuses_masks_across_seeks_and_snapshots_scene(
    tmp_path, monkeypatch
):
    from kara_templater.output.hook import draws

    scene = Scene(Document.create(width=64, height=32))
    box = TextObject(id="a", text="A", font_size=12, lifetime=Lifetime(0, 2))
    scene.add(box)
    reference = tmp_path / "reference.hook"
    scene.export(reference, start=0, duration=0.5, fps=30)
    original = draws._glyph_outline
    calls = []

    def record(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(draws, "_glyph_outline", record)
    prepared = scene.prepare_hook()
    scene.add(replace(box, id="b", state=VisualState(position=Vec2(32, 0))))
    prepared.export(tmp_path / "later.hook", start=1, duration=0.5, fps=60)
    prepared.export(tmp_path / "earlier.hook", start=0, duration=0.5, fps=30)
    assert calls == [1]
    assert (tmp_path / "earlier.hook").read_bytes() == reference.read_bytes()


def test_unsupported_paint_animation_reports_object_and_preserves_hook(tmp_path):
    from kara_templater import SceneCompileError

    scene = Scene(Document.create(width=32, height=32)).add(
        PathObject(
            id="moving-petal",
            path=VectorPath.rectangle(5, 3),
            lifetime=Lifetime(0, 1),
        ).animate(
            StateFunction(lambda base, p: replace(base, blur=4*p), frozenset({"blur"})), duration=1
        )
    )
    output = tmp_path / "existing.hook"
    output.write_bytes(b"previous export")
    with pytest.raises(SceneCompileError, match="StateFunction") as error:
        scene.export(output)
    assert error.value.object_id == "moving-petal"
    assert "0s" in str(error.value)
    assert output.read_bytes() == b"previous export"


def test_shader_motion_can_color_the_fill_and_outline_through_a_fade(tmp_path, vulkan):
    from kara_templater import ShaderMotion

    node = PathObject(
        id="box",
        path=VectorPath.rectangle(16, 16),
        lifetime=Lifetime(0, 1),
        state=VisualState(position=Vec2(8, 8), border=3),
    ).animate(
        ShaderMotion(
            lambda base, p: replace(
                base,
                fill=Color(round(255 * p), 0, 0),
                outline=Color(0, round(255 * (1 - p)), 0),
                opacity=base.opacity * (1 - p),
            ),
            frozenset({"fill", "outline", "opacity"}),
            "fill=vec3(p,0.,0.); outline=vec3(0.,1.-p,0.); alpha*=1.-p;",
        ),
        duration=1,
    )
    Scene(Document.create(width=32, height=32)).add(node).export(
        tmp_path / "color.hook", fps=2
    )
    raw = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-init_hw_device",
            "vulkan=vk",
            "-f",
            "lavfi",
            "-i",
            "color=black:s=32x32:r=2:d=1",
            "-vf",
            "libplacebo=dithering=none:custom_shader_path=color.hook",
            "-threads",
            "1",
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
            "-",
        ],
        cwd=tmp_path,
    )

    def sample(frame, x):
        index = (frame * 32 * 32 + 16 * 32 + x) * 3
        return tuple(raw[index : index + 3])

    assert sample(0, 16) == pytest.approx((0, 0, 0), abs=3)
    assert sample(0, 6) == pytest.approx((0, 255, 0), abs=3)
    # The translucent fill uses the cutout outline, so green cannot show through it.
    assert sample(1, 16) == pytest.approx((64, 0, 0), abs=3)
    assert sample(1, 6) == pytest.approx((0, 64, 0), abs=3)


@pytest.mark.parametrize("portable", [False, True])
def test_group_rectangles_use_their_own_clock_and_cut_extrusion(tmp_path, vulkan, portable):
    from kara_templater import compile_scene_hook

    drawing = PathObject(
        id="face", path=VectorPath.rectangle(28, 34), lifetime=Lifetime(.5, 1.75),
        clock_start=.75,
        clip=RectangleClip(
            4, 0, 36, 40, space="local",
            deform=RectangleKeyframes(((-.25, (4, 0, 36, 40)), (.75, (12, 0, 40, 40)))),
        ),
        extrusion=Extrusion(Vec2(8, 0), Color(255, 0, 0)),
    )
    inner = ObjectGroup(
        id="row", children=(drawing,), lifetime=Lifetime(.25, 1.75),
        state=VisualState(position=Vec2(7, 5)), clip=RectangleClip(0, 12, 64, 32),
    )
    outer = ObjectGroup(
        id="viewport", children=(inner,), lifetime=Lifetime(.25, 1.75), clock_start=.5,
        clip=RectangleClip(
            8, 0, 24, 48, deform=RectangleKeyframes((
                (0, (8, 0, 24, 48)), (.5, (20, 0, 40, 48)),
                (.5, (20, 0, 20, 48)), (1, (20, 0, 56, 48)),
            )),
        ),
    )
    scene = Scene(Document.create(width=64, height=48)).add(outer)
    if portable:
        (tmp_path / "group.hook").write_bytes(compile_scene_hook(scene.to_portable(fps=4, start=.5, duration=1.25)))
    else:
        scene.export(tmp_path / "group.hook", fps=4, start=.5, duration=1.25)
    raw = subprocess.check_output([
        "ffmpeg", "-v", "error", "-init_hw_device", "vulkan=vk", "-f", "lavfi", "-i",
        "color=c=black:s=64x48:r=4", "-vf", "libplacebo=custom_shader_path=group.hook:format=rgb24",
        "-frames:v", "5", "-threads", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
    ], cwd=tmp_path)

    def pixel(frame, x, y=20):
        offset = 3 * ((48 * frame + y) * 64 + x)
        return tuple(raw[offset:offset + 3])

    white, red, black = (255, 255, 255), (255, 0, 0), (0, 0, 0)
    assert pixel(0, 10) == pytest.approx(black, abs=3)
    assert pixel(0, 11) == pytest.approx(white, abs=3)
    assert pixel(0, 24) == pytest.approx(black, abs=3)
    assert pixel(1, 20) == pytest.approx(white, abs=3)
    assert pixel(1, 20, 11) == pytest.approx(black, abs=3)
    assert pixel(1, 20, 12) == pytest.approx(white, abs=3)
    assert pixel(1, 20, 32) == pytest.approx(black, abs=3)
    assert pixel(2, 21) == pytest.approx(black, abs=3)
    assert pixel(3, 37) == pytest.approx(red, abs=3)
    assert pixel(3, 38) == pytest.approx(black, abs=3)
    assert pixel(4, 40) == pytest.approx(red, abs=3)
    assert pixel(4, 49) == pytest.approx(black, abs=3)


@pytest.mark.parametrize("reverse,feather,vertical,outer_width,inherited", [
    (False, 0, False, 3, False), (True, 8, False, 3, False),
    (False, 0, True, 3, False), (False, 0, False, 6, False), (True, 8, False, 3, True),
])
def test_shader_wipe_matches_split_draws_in_playback(
    tmp_path, vulkan, monkeypatch, reverse, feather, vertical, outer_width, inherited,
):
    from kara_templater import (
        BLUE,
        RED,
        KaraokeEffects,
        Line,
        LyricGradient,
        SecondaryOutline,
        Style,
        Track,
        build_lyric_scene,
        compile_scene_hook,
    )
    from kara_templater.output.hook import export as hook

    doc = Document.create(width=160, height=96, styles=(Style(fontname="DejaVu Sans", fontsize=24, outline=2),))
    doc.records.append(Line(text=r"{\k80}Q", start_time=400, end_time=1200))
    scene = build_lyric_scene(doc, tracks=(Track(id="vocal", vertical=vertical, effects=(KaraokeEffects(
        highlight="none", entry="none", exit="none", reverse_wipe=reverse, hook_feather=feather,
        base_material=LyricGradient((BLUE, RED)), after_outline=RED,
        secondary_outline=SecondaryOutline(RED, 3), after_secondary_outline=SecondaryOutline(BLUE, outer_width),
    ),)),))
    if inherited:
        scene = Scene(doc).add(ObjectGroup(
            id="viewport", children=tuple(node for node in scene.objects if isinstance(node, ObjectGroup)),
            lifetime=Lifetime(0, 2), clip=RectangleClip(0, 0, 83, 96),
        ))
    masks = []
    atlas_add = hook._core.MaskAtlas.add

    def record(atlas, width, height, pixels):
        masks.append((width, height))
        return atlas_add(atlas, width, height, pixels)

    monkeypatch.setattr(hook._core.MaskAtlas, "add", record)

    def play(name, *, portable=False):
        if portable:
            (tmp_path / name).write_bytes(compile_scene_hook(scene.to_portable(fps=10, start=0.2, duration=1.3)))
        else:
            _export_resolved(scene, tmp_path / name, fps=10, start=0.2, duration=1.3)
        return subprocess.check_output([
            "ffmpeg", "-v", "error", "-init_hw_device", "vulkan=vk", "-f", "lavfi", "-i",
            "color=c=black:s=160x96:r=10", "-vf", f"libplacebo=dithering=none:custom_shader_path={name}:format=rgb24",
            "-frames:v", "13", "-threads", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
        ], cwd=tmp_path)

    fused = play("wipe.hook")
    fused_count = len(masks)
    masks.clear()
    monkeypatch.setattr(hook, "match_wipe", lambda *_: None)
    split = play("split.hook")
    if outer_width == 3:
        assert fused_count > 0 and len(masks) == 2 * fused_count
    else:
        # Only the face and primary outline share coverage.
        assert fused_count < len(masks) < 2 * fused_count
    assert any(fused)
    if inherited:
        assert all(not any(fused[row + 3 * 83:row + 3 * 160])
                   for row in range(0, len(fused), 3 * 160))
    assert fused[:160 * 96 * 3] != fused[-160 * 96 * 3:]
    assert fused == split
    assert play("portable.hook", portable=True) == split


@pytest.mark.parametrize(("reverse", "wide_glow"), [(False, False), (True, False), (False, True)])
def test_shader_color_bands_match_gradient_scanline_strips(tmp_path, vulkan, monkeypatch, reverse, wide_glow):
    from kara_templater import (
        BLUE,
        RED,
        Glow,
        KaraokeEffects,
        LyricGradient,
        SecondaryOutline,
        Track,
        build_lyric_scene,
        compile_scene_hook,
    )
    from kara_templater.output.hook import export as hook

    doc = Document.create(width=192, height=112, styles=(Style(fontname="DejaVu Sans", fontsize=30, outline=2),))
    doc.records.append(Line(text=r"{\k35}M{\k40}i", start_time=700, end_time=1600))
    effects = KaraokeEffects(
        entry="tilt_pop", exit="spin_flip", highlight="utopia_scanline", reverse_wipe=reverse,
        scanline_width=12, scanline_softness=5, sweep_angle=19,
        scanline_material=LyricGradient((WHITE, BLUE)),
        base_material=LyricGradient((BLUE, WHITE)), material=LyricGradient((RED, WHITE)),
        secondary_outline=SecondaryOutline(RED, 1),
        base_glow=Glow(BLUE, blur=4, border=4, opacity=0.6),
        glow=Glow(RED, blur=4, border=4, opacity=0.4),
    )
    if wide_glow:
        doc = Document.create(width=1920, height=1080, styles=(
            Style(fontname="DejaVu Sans", fontsize=88, bold=True, outline=5, shadow=0),
        ))
        doc.records.append(Line(text=r"{\k90}Bright {\k110}light", start_time=503, end_time=2503))
        effects = KaraokeEffects(
            highlight="utopia_scanline", hook_feather=16, scanline_width=32, scanline_softness=12,
            scanline_material=LyricGradient((WHITE, BLUE)),
            secondary_outline=SecondaryOutline(RED, 8), after_secondary_outline=SecondaryOutline(BLUE, 8),
            base_glow=Glow(BLUE, blur=16, border=12), glow=Glow(RED, blur=18, border=14),
        )
    scene = build_lyric_scene(doc, tracks=(Track(id="vocal", effects=(effects,)),))

    partial_bands = set()
    resolve = hook._band_spans

    def record_bands(band, spans):
        result = resolve(band, spans)
        partial_bands.update(group.layout.orders for rows in result.values() for _, group in rows if group)
        return result

    monkeypatch.setattr(hook, "_band_spans", record_bands)

    def play(name, *, portable=False):
        if portable:
            (tmp_path / name).write_bytes(compile_scene_hook(scene.to_portable(fps=20, start=0.25, duration=2)))
        else:
            _export_resolved(scene, tmp_path / name, fps=20, start=0.25, duration=2)
        return subprocess.check_output([
            "ffmpeg", "-v", "error", "-init_hw_device", "vulkan=vk", "-f", "lavfi", "-i",
            "color=c=black:s=192x112:r=20", "-vf", f"libplacebo=custom_shader_path={name}:format=rgb24",
            "-frames:v", "40", "-threads", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
        ], cwd=tmp_path)

    packed = play("band.hook")
    _, records, _ = (tmp_path / "band.hook").read_text().split("\n\n", 2)
    data = array("f")
    data.frombytes(bytes.fromhex(records.splitlines()[-1]))
    # Follow the compiled tile timelines to the band paint used by each draw.
    directory = int(data[6])
    tile_count = int(data[5]) * ((int(data[4]) + 63) // 64)
    lists = {int(data[key]) for track in map(int, data[directory:directory + tile_count]) if track >= 0
             for key in range(track + 2, track + 2 + 2 * int(data[track]), 2)}
    commands = {int(cmd) for addr in lists if addr >= 0 for cmd in data[addr + 1:addr + 1 + int(data[addr])]}
    band_opacity_modes = set()
    for cmd in commands:
        tag = int(data[cmd])
        state = cmd + 3 if tag >= 0 else -4 - tag
        if data[state + 1] == -6:
            plane = cmd if tag >= 0 else int(data[cmd + 3])
            band_opacity_modes.add(data[int(data[plane + 2]) + 2])
    monkeypatch.setattr(hook, "match_band", lambda *_: None)
    monkeypatch.setattr(hook, "visible_windows", lambda _keys, _origin, clock: ((clock.start, clock.end),))
    original = play("strips.hook")

    assert packed == original
    saved = play("portable.hook", portable=True)
    assert max(abs(a - b) for a, b in zip(saved, original, strict=True)) <= 2
    assert any(packed)
    if wide_glow:
        # A fully opaque centre can use another libass border bitmap. Its
        # translucent neighbours must still share one lookup on either side.
        assert any(max(left) + 2 == min(right) for left in partial_bands for right in partial_bands)
    assert band_opacity_modes and band_opacity_modes <= {0, 1}
    assert (tmp_path / "band.hook").stat().st_size <= (tmp_path / "strips.hook").stat().st_size


@pytest.mark.parametrize(("angle", "reverse", "feather"), [(None, False, 4), (-28, True, 4), (28, False, 0)])
def test_slanted_wipe_projects_color_boundary_in_playback(tmp_path, vulkan, angle, reverse, feather):
    from kara_templater import (
        BLUE,
        RED,
        KaraokeEffects,
        Layout,
        Track,
        VectorGuide,
        build_lyric_scene,
    )

    width, height = 128, 112
    doc = Document.create(width=width, height=height, styles=(
        Style(fontname="DejaVu Sans", fontsize=64, italic=angle is None, outline=0, shadow=0),
    ))
    doc.records.append(Line(text=r"{\k100}/", end_time=1000))
    effect = KaraokeEffects(
        entry="none", exit="none", highlight="none", before_fill=BLUE, after_fill=RED,
        reverse_wipe=reverse, sweep_angle=angle, hook_feather=feather,
    )
    guide = VectorGuide(VectorPath.polygon(
        Vec2(0, 0), Vec2(0.65, 0), Vec2(0.65, -0.65), Vec2(0, -0.65),
    ), advance=0.65)
    scene = build_lyric_scene(doc, tracks=(
        Track(id="voice", layout=Layout(position=Vec2(22, 12)), effects=(effect,), guide_symbols={"/": guide}),
    ))
    hook = tmp_path / "sweep.hook"
    scene.export(hook, fps=4, duration=1)
    raw = subprocess.check_output([
        "ffmpeg", "-v", "error", "-init_hw_device", "vulkan=vk", "-f", "lavfi", "-i",
        "color=c=black:s=128x112:r=4", "-vf", f"libplacebo=custom_shader_path={hook}:format=rgb24",
        "-frames:v", "4", "-threads", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
    ])
    frame = raw[2 * width * height * 3:3 * width * height * 3]
    boundaries = []
    for y in range(height):
        row = y * width * 3
        reds = [x for x in range(width) if frame[row + 3*x] > 180]
        blues = [x for x in range(width) if frame[row + 3*x + 2] > 180]
        if reds and blues:
            boundaries.append((y, min(reds) if reverse else max(reds)))
    assert len(boundaries) > 20
    y0, x0 = boundaries[4]
    y1, x1 = boundaries[-5]
    assert (x1 - x0) / (y1 - y0) == pytest.approx(-tan(radians(19 if angle is None else angle)), abs=0.08)


def test_composed_parent_and_child_use_same_world_pose_in_hook(tmp_path, vulkan):
    from kara_templater import FadeIn, Jump, Transform

    lifetime = Lifetime(0, 1)
    shape = PathObject(id="icon", lifetime=lifetime, path=VectorPath.rectangle(12, 12),
                       state=VisualState(position=Vec2(60, 50), fill=WHITE, opacity=.6))
    shape = shape.animate(Jump(8), duration=1, compose=True)
    row = ObjectGroup(id="row", lifetime=lifetime, children=(shape,)).animate(
        FadeIn(rate=lambda p: p), duration=1, compose=True,
    ).animate(Transform(offset=lambda p: Vec2(40 * p * p, 0)), duration=1, compose=True)
    reference = PathObject(id="reference", lifetime=lifetime, path=shape.path,
                           state=VisualState(position=Vec2(20, 20), fill=WHITE, opacity=.3))
    scene = Scene(Document.create(width=160, height=120)).add(row, reference)
    pose = scene.evaluator().at("icon", .5)
    assert pose.position == Vec2(70, 42)
    assert pose.opacity == pytest.approx(.3)
    frames = _render_hook(scene, tmp_path, fps=10)

    def pixel(x, y):
        address = ((5 * 120 + y) * 160 + x) * 3
        return frames[address]

    assert pixel(76, 48) == pytest.approx(pixel(26, 26), abs=2)
    assert pixel(76, 48) > pixel(65, 55) + 20


@pytest.mark.parametrize(("space", "reverse", "center"), (
    ("parent", False, -20), ("parent", True, 0), ("local", False, 20), ("local", True, 20),
))
def test_composed_transform_follows_declaration_order(space, reverse, center):
    from kara_templater import Transform

    obj = PathObject(id="icon", lifetime=Lifetime(0, 1), path=VectorPath.circle(1),
                     state=VisualState(position=Vec2(10, 0)))
    operations = [Transform(offset=Vec2(10, 0)), Transform(rotation=180, pivot=Vec2(), pivot_space=space)]
    for operation in reversed(operations) if reverse else operations:
        obj = obj.animate(operation, duration=1, compose=True)
    pose = obj.at(.5)
    assert (pose.position.x, pose.position.y) == pytest.approx((center, 0))


def test_continuous_declared_transform_order_places_each_row_at_its_own_center(tmp_path, vulkan):
    from kara_templater import Transform

    life = Lifetime(.003, 1.003)
    scene = Scene(Document.create(width=128, height=64))
    operations = (Transform(offset=Vec2(10, 0)), Transform(rotation=180, pivot=Vec2(), pivot_space="parent"))
    for index, (ordered, height) in enumerate(((operations, 18), (reversed(operations), 46))):
        dot = PathObject(id=f"dot-{index}", lifetime=life, path=VectorPath.circle(4),
                         state=VisualState(position=Vec2(10, 0)))
        for operation in ordered:
            dot = dot.animate(operation, duration=1, compose=True)
        scene.add(ObjectGroup(id=f"row-{index}", lifetime=life, children=(dot,),
                              state=VisualState(position=Vec2(64, height))))
    hook = tmp_path / "transform-order.hook"
    scene.export_continuous(hook)
    pixels = _hook_at_time(tmp_path, hook.read_bytes(), .503, 128, 64)
    for index, (x, y) in enumerate(((44, 18), (64, 46))):
        expected = scene.evaluator().at(f"dot-{index}", .503)
        assert (expected.position.x, expected.position.y) == pytest.approx((x, y))
        lit = [i % 128 for i, red in enumerate(pixels[::3]) if red > 127 and i // 128 == y]
        assert lit and abs((min(lit) + max(lit) + 1) / 2 - x) <= .5


def test_author_wgsl_offset_moves_ink_across_a_tile_boundary(tmp_path, vulkan):
    from kara_templater import wgsl_offset

    shake = wgsl_offset("""
        fn shake(progress: f32, amplitude: f32) -> vec2<f32> {
            let phase = 6.2831853 * progress;
            return vec2<f32>(amplitude * sin(phase), 0.0);
        }
    """, 18, entry="shake")
    shape = PathObject(id="third-party", lifetime=Lifetime(0, 1), path=VectorPath.rectangle(8, 8),
                       state=VisualState(position=Vec2(60, 36), fill=WHITE))
    scene = Scene(Document.create(width=160, height=120)).add(shape.animate(shake, duration=1, compose=True))
    evaluator = scene.evaluator()
    frames = _render_hook(scene, tmp_path, fps=4)
    for frame, x in ((3, 42), (1, 78), (0, 60), (2, 60)):
        assert evaluator.at(shape.id, frame / 4).position.x == pytest.approx(x, abs=1e-5)
        address = ((frame * 120 + 40) * 160 + x + 4) * 3
        assert frames[address] > 230


def test_sampled_local_clip_uses_reachable_rows_outside_placeholder(tmp_path, vulkan):
    from kara_templater import RectangleFunction

    clip = RectangleClip(0, 0, 1, 1, space="local",
                         deform=RectangleFunction(lambda t: (0, 10, 20*t, 20) if t > 0 else None))
    shape = PathObject(id="clipped", lifetime=Lifetime(0, 1), path=VectorPath.rectangle(20, 20), clip=clip,
                       state=VisualState(position=Vec2(30, 30), fill=WHITE))
    pixels = _render_hook(Scene(Document.create(width=160, height=120)).add(shape), tmp_path, fps=2)
    def at(x, y):
        return pixels[((120 + y) * 160 + x) * 3]
    assert at(34, 45) > 240
    assert at(45, 45) < 5


def test_parent_translation_and_child_pulse_have_independent_curves(tmp_path, vulkan):
    from kara_templater import StatePatch, Tween

    life = Lifetime(0, 1)
    child = PathObject(id="child", lifetime=life, path=VectorPath.rectangle(8, 8),
                       state=VisualState(position=Vec2(0, 32), fill=WHITE)).animate(
        ScalePulse(peak=2, peak_at=.5), duration=1,
    )
    parent = ObjectGroup(id="parent", lifetime=life, children=(child,)).animate(
        Tween(StatePatch(position=Vec2(80, 0)), rate=ease_in), duration=1,
    )
    scene = Scene(Document.create(width=160, height=120)).add(parent)
    pose = scene.evaluator().at("child", .5)
    assert pose.position == Vec2(20, 32) and pose.scale == Vec2(2, 2)
    frames = _render_hook(scene, tmp_path, fps=4)
    def pixel(x):
        return frames[((2*120 + 39)*160 + x)*3]
    assert pixel(33) > 240 and pixel(39) < 5


def _hook_at_time(directory, source, time, width, height):
    path = directory / "probe.hook"
    path.write_bytes(source.replace(
        b"//!MAXIMUM 10000000\n-1\n",
        f"//!MAXIMUM 10000000\n{time}\n".encode(),
        1,
    ))
    return subprocess.check_output([
        "ffmpeg", "-v", "error", "-init_hw_device", "vulkan=vk",
        "-f", "lavfi", "-i", f"color=black:s={width}x{height}",
        "-vf", f"libplacebo=dithering=none:custom_shader_path={path}:format=rgb24",
        "-frames:v", "1", "-pix_fmt", "rgb24", "-threads", "1", "-f", "rawvideo", "-",
    ])


def test_continuous_hook_uses_subframe_lifetimes_motion_and_clip_resets(tmp_path, vulkan):
    from kara_templater import Tween
    from kara_templater.scene_animation import StatePatch

    scene = Scene(Document.create(width=160, height=48)).add(PathObject(
        id="moving", lifetime=Lifetime(1.003, 2.003), path=VectorPath.rectangle(10, 10),
        clip=RectangleClip(0, 0, 10, 10, space="local", deform=RectangleKeyframes((
            (0, (0, 0, 10, 10)),
            (0.366, (0, 0, 10, 10)),
            (0.366, (0, 0, 5, 10)),
        ))),
        state=VisualState(position=Vec2(40, 8)),
    ).animate(Tween(StatePatch(position=Vec2(120, 8))), duration=1))
    original = tmp_path / "scene.hook"
    scene.export_continuous(original, start=0.987, duration=1.2)
    source = original.read_bytes()

    def image(time):
        pixels = _hook_at_time(tmp_path, source, time, 160, 48)
        return tuple((i % 160, i // 160) for i, red in enumerate(pixels[::3]) if red > 127)

    first = image(1.253)
    later = image(1.261)
    assert first and later and min(later)[0] == min(first)[0] + 1
    assert not image(2.003)
    assert not image(1.0029)
    assert image(1.003)
    assert len(image(1.3689)) == 2 * len(image(1.369))
    assert image(1.253) == first


def test_continuous_hook_rejects_opaque_python_without_replacing_export(tmp_path):
    from kara_templater import RectangleFunction

    scene = Scene(Document.create(width=160, height=80)).add(PathObject(
        id="callback", path=VectorPath.rectangle(10, 10), lifetime=Lifetime(0, 1),
        clip=RectangleClip(0, 0, 10, 10, deform=RectangleFunction(lambda t: (0, 0, t + 1, 1))),
    ))
    path = tmp_path / "scene.hook"
    scene.export(path)
    old = path.read_bytes()
    with pytest.raises(SceneCompileError, match="live Python resolver"):
        scene.export_continuous(path)
    assert path.read_bytes() == old


def test_continuous_composes_parent_motion_with_local_jump_wgsl_and_fade(tmp_path, vulkan):
    from kara_templater import FadeIn, Jump, StatePatch, Tween, wgsl_offset

    scene_time = .603
    child = PathObject(
        id="icon", lifetime=Lifetime(.103, 1.4), path=VectorPath.rectangle(8, 8),
        state=VisualState(position=Vec2(52, 34)),
    ).animate(Jump(8), at=.2, duration=.6, compose=True).animate(
        wgsl_offset("fn offset(p: f32) -> vec2<f32> { return vec2<f32>(p*30.0,0.0); }"),
        at=.1, duration=.8, compose=True,
    )
    parent = ObjectGroup(id="parent", lifetime=Lifetime(0, 1.4), children=(child,)).animate(
        Tween(StatePatch(position=Vec2(30, 0)), rate=ease_in), at=.103, duration=1,
    ).animate(FadeIn(), at=.103, duration=1, compose=True)
    scene = Scene(Document.create(width=160, height=80)).add(parent)
    expected = scene.evaluator().at(child.id, scene_time)
    assert expected.position == pytest.approx(Vec2(74.5, 26))
    assert expected.opacity == .5

    hook = tmp_path / "scene.hook"
    scene.export_continuous(hook, start=scene_time, duration=.01, source_fps=100)
    pixels = subprocess.check_output([
        "ffmpeg", "-v", "error", "-init_hw_device", "vulkan=vk",
        "-f", "lavfi", "-i", "color=black:s=160x80",
        "-vf", f"libplacebo=dithering=none:custom_shader_path={hook}",
        "-frames:v", "1", "-pix_fmt", "rgb24", "-threads", "1", "-f", "rawvideo", "-",
    ])
    assert pixels[(30*160+78)*3] > 100
    assert pixels[(40*160+60)*3] < 3
    assert max(pixels) < 210

    glslc = shutil.which("glslc")
    if glslc:
        directory = tmp_path / "resources"
        scene.export_continuous_resources(directory)
        for source in ("scene.vert", "scene.vk.frag"):
            target = tmp_path / (source + ".spv")
            subprocess.run([glslc, str(directory / source), "-o", str(target)], check=True)
            if compiler := shutil.which("spirv-val"):
                subprocess.run([compiler, "--target-env", "vulkan1.0", str(target)], check=True)


def test_live_hook_queries_path_and_parent_clip_callbacks_in_local_seconds(tmp_path):
    from kara_templater import PathFunction, RectangleFunction

    path_calls, clip_calls = [], []

    def deform(base, now):
        path_calls.append(now)
        return VectorPath.rectangle(4 + 20 * now, 12)

    def clip(now):
        clip_calls.append(now)
        return (0, 0, 90, 45) if now >= .1 else None

    life = Lifetime(1.003, 2)
    child = PathObject(id="shape", lifetime=life, path=VectorPath.rectangle(4, 12),
                       deform=PathFunction(deform, max_points=10))
    parent = ObjectGroup(
        id="parent", lifetime=Lifetime(.9, 2), children=(child,),
        clip=RectangleClip(0, 0, 90, 45, deform=RectangleFunction(clip)),
    )
    scene = Scene(Document.create(width=160, height=80)).add(parent)
    live = scene.prepare_live_hook()
    for index, time in enumerate((1.253, 1.261, 1.253)):
        live.export_frame(tmp_path / str(index), time=time)
    assert path_calls == [.25, .258, .25]
    assert clip_calls == [.353, .361, .353]
    assert (tmp_path / "0" / "KARAMASK.bin").read_bytes() == (tmp_path / "2" / "KARAMASK.bin").read_bytes()
    assert (tmp_path / "0" / "KARADATA.bin").read_bytes() == (tmp_path / "2" / "KARADATA.bin").read_bytes()
    assert (tmp_path / "0" / "KARAMASK.bin").read_bytes() != (tmp_path / "1" / "KARAMASK.bin").read_bytes()


def test_continuous_resources_keep_submillisecond_events_after_one_hour(tmp_path):
    from kara_templater.output.hook.clock import shader_seconds

    lifetime = Lifetime(3600.003, 3600.0035)
    scene = Scene(Document.create(width=128, height=64)).add(
        PathObject(id="brief", lifetime=lifetime, path=VectorPath.rectangle(10, 10)),
    )
    directory = tmp_path / "resources"
    scene.export_continuous_resources(directory, start=3600, duration=.01)
    data = array("f")
    data.frombytes((directory / "KARADATA.bin").read_bytes())
    track = int(data[int(data[6])])
    assert data[track] == 3
    assert tuple(data[track + 1:track + 6:2]) == (
        shader_seconds(3600), shader_seconds(lifetime.start), shader_seconds(lifetime.end),
    )
    assert data[track + 2] < 0 <= data[track + 4] and data[track + 6] < 0


def test_continuous_hook_switches_at_adjacent_gpu_timestamps_after_one_hour(tmp_path, vulkan):
    # These boundaries are exactly one float32 tick apart at 3600 seconds.
    tick = 2 ** -12
    start = 3600 + 12 * tick
    boundary = start + tick
    end = boundary + tick
    scene = Scene(Document.create(width=32, height=32)).add(*(
        PathObject(id=name, lifetime=life, path=VectorPath.rectangle(12, 12),
                   state=VisualState(position=Vec2(8, 8), fill=color))
        for name, life, color in (
            ("old", Lifetime(start, boundary), Color(255, 0, 0)),
            ("new", Lifetime(boundary, end), Color(0, 0, 255)),
        )
    ))
    hook = tmp_path / "handoff.hook"
    scene.export_continuous(hook, start=3600, duration=.01)
    source = hook.read_bytes()
    for time, expected in [(boundary, (0, 0, 255)), (end, (0, 0, 0)),
                           (start, (255, 0, 0)), (start - tick, (0, 0, 0)),
                           (boundary, (0, 0, 255))]:
        frame = _hook_at_time(tmp_path, source, time, 32, 32)
        center = (14 * 32 + 14) * 3
        assert tuple(frame[center:center + 3]) == pytest.approx(expected, abs=2)


def test_continuous_material_step_and_clip_reset_share_the_object_clock(tmp_path, vulkan):
    class ChangeInk(MaterialEffect):
        wgsl = """
fn shade(ink: vec4<f32>, ctx: KaraPaintContext, v: f32) -> vec4<f32> {
    return vec4<f32>(1.0-v, 0.0, v, ink.a);
}
"""

        def _arguments(self):
            return (_PaintTrack(((0, 0), (.125, 0), (.125, 1))),)

    class TintBlue(MaterialEffect):
        wgsl = """
fn shade(ink: vec4<f32>, ctx: KaraPaintContext) -> vec4<f32> {
    return vec4<f32>(ink.b, ink.b, 0.0, ink.a);
}
"""

    full = (0, 0, 16, 16)
    scene = Scene(Document.create(width=32, height=32)).add(PathObject(
        id="ink", lifetime=Lifetime(.125, .5), path=VectorPath.rectangle(16, 16),
        state=VisualState(position=Vec2(8, 8)),
        clip=RectangleClip(*full, space="local", deform=RectangleKeyframes((
            (0, full), (.125, full), (.125, (0, 0, 8, 16)),
        ))),
        material_effects=(MaterialClip(effect=ChangeInk()),
                          MaterialClip(effect=TintBlue(), start=.125, duration=.0625)),
    ))
    hook = tmp_path / "material.hook"
    scene.export_continuous(hook)
    source = hook.read_bytes()
    red, yellow, blue, black = (255, 0, 0), (255, 255, 0), (0, 0, 255), (0, 0, 0)
    for time, left, right in [(0.2499, red, red), (.25, yellow, black),
                              (.3125, blue, black), (.25, yellow, black)]:
        pixels = _hook_at_time(tmp_path, source, time, 32, 32)
        for x, expected in [(12, left), (20, right)]:
            offset = (16 * 32 + x) * 3
            assert tuple(pixels[offset:offset + 3]) == pytest.approx(expected, abs=2)


@pytest.mark.parametrize(("softness", "strength", "gradient"), [(0, 1, False), (0, .38, False), (5, 1, False), (5, 1, True)])
def test_portable_note_pulses_and_scanline_follow_the_scene_handoff(tmp_path, vulkan, softness, strength, gradient):
    from pathlib import Path

    from kara_templater import (
        Box,
        KaraokeEffects,
        LyricGradient,
        SecondaryOutline,
        Track,
        build_lyric_scene,
        compile_track_hook,
        load_font,
    )

    font = Path(__file__).with_name("fonts") / "DejaVuSans.ttf"
    doc = Document.parse(r"""[Script Info]
PlayResX: 640
PlayResY: 360
[Events]
Format: Start, End, Text
Dialogue: 0:00:01.00,0:00:02.00,{\k60}A|rub
Dialogue: 0:00:02.30,0:00:03.30,{\k20}f fi""")
    style = Style(fontname=load_font(font).family, fontsize=40, outline=2, shadow=0)
    ramp = LyricGradient((Color(110, 240, 255), Color(30, 64, 220)), channel="both")
    effect = KaraokeEffects(
        base_material=(lambda line, target: ramp(line, target) if line.layout.lyrics.body.text == "A" else None)
        if gradient else None,
        entry="tilt_pop", exit="spin_flip", highlight="utopia_scanline",
        before_fill=WHITE, after_fill=Color(30, 160, 210), before_outline=Color(0, 0, 0), after_outline=Color(0, 0, 0),
        secondary_outline=SecondaryOutline(Color(170, 150, 100), 1.75),
        scanline_color=Color(255, 60, 160), scanline_width=10, scanline_softness=softness, scanline_strength=strength,
    )
    reference = build_lyric_scene(doc, tracks=(Track(id="x", styles=(style,), effects=(effect,), region=Box(10, 20, 615, 320)),))
    _export_resolved(reference, tmp_path / "reference.hook", duration=4, fps=12)
    portable = compile_track_hook(
        doc, {"size": 40, "border": 2, "track": {"region": [10, 20, 615, 320],
                                                "transitions": {"entry": "tilt_pop", "exit": "spin_flip"}}},
        {"end": 4, "sourceFps": 12,
         "gradient": {"colors": [[110, 240, 255], [30, 64, 220]], "channel": "both",
                      "units": [{"text": "A", "reading": "rub"}]} if gradient else None,
         "secondaryOutline": {"color": 0xaa966400, "width": 1.75},
         "highlight": {"type": "wipe", "color": 0x1ea0d200, "pulse": "utopia",
                       "scanline": {"color": 0xff3ca000, "width": 10, "softness": softness, "strength": strength}}},
        fonts=(font.read_bytes(),),
    )
    (tmp_path / "portable.hook").write_bytes(portable)

    def frames(name):
        return subprocess.check_output([
            "ffmpeg", "-v", "error", "-init_hw_device", "vulkan=vk", "-f", "lavfi", "-i", "color=0x444444:s=640x360:r=12:d=4",
            "-vf", f"libplacebo=dithering=none:custom_shader_path={name}.hook:format=rgb24",
            "-threads", "1", "-pix_fmt", "rgb24", "-f", "framemd5", "-",
        ], cwd=tmp_path)

    assert frames("portable") == frames("reference")


def test_continuous_tile_bounds_match_full_screen_during_turn_and_stretch(tmp_path, vulkan, monkeypatch):
    from kara_templater import StatePatch, Tween
    from kara_templater._karaoke_motion import glow_transition
    from kara_templater.output.hook import export

    width, height, rate = 384, 192, 47
    scene = Scene(Document.create(width=width, height=height))
    life = Lifetime(.003, 1.003)
    # Rotation, skew and an external pivot carry this soft fixed-width pen across tile edges.
    path = PathObject(
        id="stretch", path=VectorPath.rectangle(48, 16), lifetime=life, scale_border=False,
        state=VisualState(position=Vec2(170, 70), rotation=24, skew=Vec2(.1, -.2),
                          border=5, blur=3, outline=Color(0, 220, 180)),
        clip=RectangleClip(-20, -12, 65, 30, space="local"),
    ).animate(glow_transition(True, Vec2(-112, 17), echo=18), duration=1)
    turning = PathObject(
        id="turn", path=VectorPath.circle(11), lifetime=life,
        state=VisualState(position=Vec2(35, 115), fill=Color(240, 40, 50)),
    ).animate(Tween(StatePatch(position=Vec2(270, 112))), duration=.411).animate(
        Tween(StatePatch(position=Vec2(116, 34))), at=.411, duration=.589)
    scene.add(path, turning)

    def render(name):
        hook = tmp_path / name
        if name == "all-tiles.hook":
            _export_resolved(scene, hook, start=life.start, duration=1, source_fps=rate, fps=None)
        else:
            scene.export_continuous(hook, start=life.start, duration=1, source_fps=rate)
        return subprocess.check_output([
            "ffmpeg", "-v", "error", "-init_hw_device", "vulkan=vk", "-f", "lavfi",
            "-i", f"color=black:s={width}x{height}:r={rate}:d=1", "-vf",
            f"libplacebo=dithering=none:custom_shader_path={hook}:format=rgb24",
            "-pix_fmt", "rgb24", "-threads", "1", "-f", "rawvideo", "-",
        ])

    indexed = render("indexed.hook")
    commands = (tmp_path / "indexed.hook").read_text().split("\n\n", 2)[1]
    data = array("f")
    data.frombytes(bytes.fromhex(commands.splitlines()[-1]))
    tracks = int(data[6])
    tile_count = (width // export._TILE) * (height // export._TILE)
    assert len(set(data[tracks:tracks + tile_count])) > 1

    # The opaque-motion envelope puts every plane in every tile. Use the same
    # draw stream and clock to check where the analytic tile bounds discard work.
    full_screen = []
    def unbounded(*args, **kwargs):
        full_screen.append(1)
        return bytes(4)

    monkeypatch.setattr(export, "_coverage_motion", unbounded)
    assert render("all-tiles.hook") == indexed
    assert full_screen
    assert max(indexed[1::3]) > 150  # The green outline survives the local clip.
    frame_size = width * height * 3
    for index in (1, 12, 19, 20, 32, 46):
        frame = indexed[index * frame_size:(index + 1) * frame_size]
        state = scene.evaluator().at(turning.id, life.start + index / rate)
        x, y = round(state.position.x), round(state.position.y)
        pixel = 3 * (y * width + x)
        assert frame[pixel] > 180 and frame[pixel + 1] < 100

def test_continuous_star_cue_crosses_and_bounces_inside_moving_fading_row(tmp_path, vulkan):
    from kara_templater import (
        CueContext,
        EventOrigin,
        FadeIn,
        Jump,
        OnCrossing,
        SourceRef,
        StatePatch,
        Tween,
        WipeCue,
    )

    life = Lifetime(.103, 1.303)
    context = CueContext("stars", life, (life.start, life.end), EventOrigin((SourceRef("lead"),), "cue"))
    cue = WipeCue(shape="star", size=20, count=3, spacing=20,
                  before=Color(0, 0, 255), after=Color(255, 0, 0),
                  on_crossing=(OnCrossing(Jump(8), .2),))(context)
    row = ObjectGroup(id="row", lifetime=life, children=cue.objects,
                      state=VisualState(position=Vec2(10, 32))).animate(
        Tween(StatePatch(position=Vec2(34, 32))), duration=1.2,
    ).animate(FadeIn(), duration=1.2, compose=True)
    scene = Scene(Document.create(width=160, height=80)).add(row)
    path = tmp_path / "stars.hook"
    scene.export_continuous(path)
    source = path.read_bytes()
    evaluator = scene.evaluator()

    def sample(time, index, jumping):
        pixels = _hook_at_time(tmp_path, source, time, 160, 80)
        local = time - life.start
        left = round(10 + 20 * local + 40 * index)
        top = 24 if jumping else 32
        state = evaluator.at(f"stars/icon:{index}/wipe:after", time)
        assert (state.position.x, state.position.y) == pytest.approx((10 + 20 * local + 40 * index, top))
        assert state.opacity == pytest.approx(local / 1.2)
        colors = []
        for y in range(80):
            for x in range(left, left + 20):
                pos = 3 * (y * 160 + x)
                red, _, blue = pixels[pos:pos + 3]
                if abs(red - blue) > 12:
                    colors.append((x, y, red > blue))
        assert colors and top - 1 <= min(y for _, y, _ in colors) <= top + 4
        red_x = [x for x, _, red in colors if red]
        blue_x = [x for x, _, red in colors if not red]
        if jumping:
            assert red_x and not blue_x
        else:
            assert red_x and blue_x
            assert max(red_x) <= min(blue_x)
            assert abs(min(blue_x) - (left + 10)) <= 1
        return pixels

    middle_hit = sample(.703, 1, False)
    sample(1.203, 2, True)
    sample(.303, 0, False)
    sample(.803, 1, True)
    assert sample(.703, 1, False) == middle_hit


def test_portable_group_preserves_child_clock_and_screen_clip(tmp_path, vulkan):
    from kara_templater import StatePatch, Tween, compile_scene_hook

    block = PathObject(id="block", path=VectorPath.rectangle(16, 12), lifetime=Lifetime(0, 2),
                       state=VisualState(position=Vec2(0, 4))).animate(
                           Tween(StatePatch(position=Vec2(16, 4))), duration=2)
    parent = ObjectGroup(id="parent", children=(block,), lifetime=Lifetime(.25, 1.75),
                         state=VisualState(position=Vec2(8, 4)),
                         clip=RectangleClip(4, 0, 60, 32, deform=RectangleKeyframes((
                             (0., (4., 0., 60., 32.)), (.75, (26., 0., 60., 32.)),
                         )))).animate(Tween(StatePatch(position=Vec2(20, 4))), duration=1.5)
    scene = Scene(Document.create(width=64, height=32)).add(parent)
    _export_resolved(scene, tmp_path / "reference.hook", fps=8, duration=2)
    portable = compile_scene_hook({
        "width": 64, "height": 32, "end": 2, "sourceFps": 8,
        "paths": {"block": [{"start": [0, 0], "segments": [[16, 0], [16, 12], [0, 12]]}]},
        "draws": [{"group": {
            "first": .25, "stop": 1.75, "base": {"position": [8, 4]},
            "calls": [{"effect": "Tween", "channels": ["position"], "parameters": [20, 4],
                       "start": .25, "duration": 1.5}],
            "clip": {"bounds": [4, 0, 60, 32], "keys": [[0, [4, 0, 60, 32]], [.75, [26, 0, 60, 32]]]},
            "draws": [{"first": 0, "stop": 2, "transform": [1, 0, 0, 1, 0, 4],
                       "path": {"shape": "block"}, "motion": {"type": "tween", "transform": [1, 0, 0, 1, 16, 4]}}],
        }}],
    })
    (tmp_path / "portable.hook").write_bytes(portable)

    def frames(name):
        return subprocess.check_output([
            "ffmpeg", "-v", "error", "-init_hw_device", "vulkan=vk", "-f", "lavfi", "-i", "color=black:s=64x32:r=8:d=2",
            "-vf", f"libplacebo=dithering=none:custom_shader_path={name}.hook:format=rgb24",
            "-threads", "1", "-pix_fmt", "rgb24", "-f", "framemd5", "-",
        ], cwd=tmp_path)

    reference = frames("reference")
    assert frames("portable") == reference
    recipe = json.dumps(scene.to_portable(fps=8, duration=2)).encode()
    (tmp_path / "authored.hook").write_bytes(compile_scene_hook(recipe))
    assert frames("authored") == reference


def test_portable_sampled_motion_composes_with_continuous_parent(tmp_path, vulkan):
    from kara_templater import (
        RectangleFunction,
        StateFunction,
        StatePatch,
        Tween,
        compile_scene_hook,
    )

    node = PathObject(id="dot", lifetime=Lifetime(.15, 1.75), path=VectorPath.rectangle(16, 8),
                      clip=RectangleClip(0, 0, 16, 8, space="local",
                                         deform=RectangleFunction(lambda t: (0, 0, 8 + 2*t, 8)))).animate(
        StateFunction(lambda s, p: replace(s, position=Vec2(8*p*p, 0)), frozenset({"position"})), duration=1)
    parent = ObjectGroup(id="row", children=(node,), lifetime=Lifetime(0, 2)).animate(
        Tween(StatePatch(position=Vec2(20, 8))), duration=2)
    scene = Scene(Document.create(width=64, height=32)).add(parent)
    portable = compile_scene_hook(scene.to_portable(start=.2, duration=1.5, fps=8))
    path = tmp_path / "reference.hook"
    for time, sample in ((.205, .2), (.506, .5), (1.156, 1.15), (1.65, 1.15)):
        # The callback holds its last sample while the parent's tween advances between ticks.
        step = replace(node, animations=(), state=node.at(sample))
        reference = Scene(scene.document).add(replace(parent, children=(step,)))
        _export_resolved(reference, path, start=.2, duration=1.5, fps=8)
        assert _hook_at_time(tmp_path, portable, time, 64, 32) == _hook_at_time(tmp_path, path.read_bytes(), time, 64, 32)

def test_hook_write_failure_retains_destination_and_removes_partial_file(tmp_path, monkeypatch):
    from kara_templater import _core

    scene = Scene(Document.create(width=32, height=32)).add(
        TextObject(id="word", text="A", font_size=12, lifetime=Lifetime(0, 1)))
    target = tmp_path / "song.hook"
    target.write_bytes(b"previous")
    def fail(_payload, fd):
        import os

        os.write(fd, b"partial")
        raise OSError("simulated disk write failure")

    monkeypatch.setattr(_core, "write_scene_hook", fail)
    with pytest.raises(OSError, match="disk write failure"):
        scene.export(target)
    assert target.read_bytes() == b"previous"
    assert list(tmp_path.iterdir()) == [target]


def test_prepared_portable_windows_retain_masks_and_text_after_input_changes(tmp_path):
    from pathlib import Path

    from kara_templater import PreparedPortableScene, compile_scene_hook

    font = (Path(__file__).parent / "fonts/DejaVuSans.ttf").read_bytes()
    text = {"value": "AV", "size": 24, "border": 1.5}
    mask = {"x": 3, "y": 4, "width": 2, "height": 2, "pixels": bytes((40, 80, 120, 160))}
    recipe = {"width": 128, "height": 96, "end": 2, "draws": [
        {"first": .25, "stop": 1.75, "text": text, "transform": [1.25, 0, .1, 1, 24, 30]},
        {"first": 0, "stop": 1, "planes": [mask]},
    ]}
    windows = ((.125, .875), (.875, 1.875))
    expected = [compile_scene_hook({**recipe, "start": a, "end": b, "sourceFps": 32}, fonts=(font,))
                for a, b in windows]
    with PreparedPortableScene(recipe, fonts=(font,)) as snapshot:
        mask["pixels"] = bytes(4)
        text["value"] = "Changed"
        with pytest.raises(ValueError, match="budget"):
            snapshot.export_hook(max_bytes=32)
        for i in (1, 0, 1):
            a, b = windows[i]
            assert snapshot.export_hook(start=a, end=b, source_fps=32) == expected[i]
        path = tmp_path / "resources"
        snapshot.export_resources(path, start=.875, end=1.875, source_fps=32)
        assert (path / "scene.frag").read_bytes() in expected[1]
        assert (path / "KARAMASK.bin").stat().st_size > 0
    snapshot.close()
    with pytest.raises(ValueError, match="closed"):
        snapshot.export_hook()


def test_binary_named_paths_preserve_cubics_and_mask_offsets():
    from struct import pack

    from kara_templater import PreparedPortableScene, compile_scene_hook

    curve = [{"start": [2.125, 3], "segments": [[8, 2], [12, 4, 7, 16, 2, 8]]}]
    binary = pack("<IIddBddB6d", 1, 2, 2.125, 3, 1, 8, 2, 3, 12, 4, 7, 16, 2, 8)
    mask = {"x": 12, "y": 6, "width": 2, "height": 2, "pixels": bytes((7, 81, 50, 124))}
    paths: dict[str, object] = {"a": curve, "b": curve}
    recipe = {"width": 32, "height": 32, "end": 1, "paths": paths, "draws": [
        {"first": 0, "stop": 1, "path": {"shape": "a"}},
        {"first": .2, "stop": 1, "path": {"shape": "b"}},
        {"first": 0, "stop": 1, "planes": [mask]},
    ]}
    expected = compile_scene_hook(recipe)
    paths["a"] = binary
    assert compile_scene_hook(recipe) == expected
    with PreparedPortableScene(recipe) as prepared:
        paths["a"] = binary[:-1]
        mask["pixels"] = bytes(4)
        assert prepared.export_hook() == expected
    with pytest.raises(ValueError):
        compile_scene_hook(recipe)
    paths["a"] = binary[:24] + b"\x05" + binary[25:]
    with pytest.raises(ValueError, match="invalid path segment"):
        compile_scene_hook(recipe)
    with pytest.raises(ValueError, match="duplicate named path"):
        compile_scene_hook({**recipe, "paths": {"a": curve}, "packedPaths": [["a", 0]]})


def test_authored_scene_header_preserves_strict_json_numbers():
    from kara_templater.portable import _scene_payload

    for invalid in (float("nan"), float("inf"), -float("inf")):
        with pytest.raises(ValueError):
            _scene_payload({"values": [None, invalid]})
    values = [None, 2**80, "null", -0.0]
    assert json.loads(_scene_payload({"values": values})[4:]) == {"values": values}


@pytest.mark.parametrize("host", (True, False))
def test_referenced_group_captures_world_pose_and_preserves_child_tween(tmp_path, vulkan, host):
    from kara_templater import FollowObject, StatePatch, Tween, compile_scene_hook

    # The empty group is a motion source. Only the follower paints pixels.
    motion = StateFunction(
        lambda s, p: replace(s, position=Vec2(12 + p*16, 0), opacity=.5), frozenset({"position", "opacity"}),
    ) if host else Tween(StatePatch(position=Vec2(28, 0), opacity=.5))
    source = ObjectGroup(id="source", children=(), lifetime=Lifetime(0, 2)).animate(motion, at=.337, duration=1)
    child = PathObject(id="dot", lifetime=Lifetime(.15, 1.8), path=VectorPath.rectangle(8, 8)).animate(
        Tween(StatePatch(position=Vec2(12, 6))), duration=1)
    follower = ObjectGroup(id="follower", children=(child,), lifetime=Lifetime(0, 2),
                           reference=FollowObject("source", offset=Vec2(3, 4), delay=.2,
                                                  channels=frozenset({"position", "opacity"})))
    scene = Scene(Document.create(width=64, height=32)).add(follower, source)
    recipe = scene.to_portable(start=.21, duration=1.3, fps=4)
    layers = recipe["motionLayers"]
    assert isinstance(layers, list)
    assert any("world" in layer for layer in layers) is (not host)
    portable = compile_scene_hook(recipe)
    path = tmp_path / "song.hook"
    scene.export(path, start=.21, duration=1.3, fps=4)
    assert path.read_bytes() == portable
    evaluator = scene.evaluator()
    for time, sample in ((1.3, 1.25), (.535, .5), (.54, .537), (.712, .537), (.22, .21)):
        group = replace(follower, reference=None, state=evaluator.at(follower.id, sample))
        _export_resolved(Scene(scene.document).add(group), path, start=.21, duration=1.3, fps=4)
        frame = _hook_at_time(tmp_path, path.read_bytes(), time, 64, 32)
        assert max(frame) > 40
        assert _hook_at_time(tmp_path, portable, time, 64, 32) == frame


def test_reference_callbacks_export_declared_edges_and_reject_unsupported_channels():
    from kara_templater import FollowObject, ReferenceFunction

    lead = ObjectGroup(id="source", children=(), lifetime=Lifetime(0, 2))
    dot = PathObject(id="dot", lifetime=Lifetime(.1, 1.8), path=VectorPath.rectangle(8, 8))
    reads = []
    def move(state, time, lookup):
        reads.append(time)
        pos = lookup("source", time).position
        return replace(state, position=pos + Vec2(9 if time >= .337 else 3, 4))

    reference = ReferenceFunction(move, ("source",), frozenset({"position"}), (.337,))
    Scene(Document.create()).add(lead, replace(dot, reference=reference)).to_portable(start=.25, duration=.5, fps=4)
    assert reads == [.25, .337, .5]
    with pytest.raises(SceneCompileError, match="dot.*face_opacity"):
        Scene(Document.create()).add(lead, replace(dot, reference=FollowObject(
            "source", channels=frozenset({"face_opacity"})))).to_portable()


def test_vector_catalog_preserves_sides_colors_and_reused_path_appearances(tmp_path):
    from kara_templater import PreparedPortableScene, compile_scene_hook
    from kara_templater.output.hook.draws import HookDrawResolver
    from kara_templater.output.hook.portable import describe

    shape = PathObject(id="first", lifetime=Lifetime(0, 2), path=VectorPath.rectangle(10, 14),
                       state=VisualState(position=Vec2(16, 12), border=1.5, face_opacity=.72,
                                         shadow=Vec2(1, 2), shadow_opacity=.5),
                       extrusion=Extrusion(Vec2(-2, 3), Color(11, 22, 33), Color(0, 0, 0)))
    scene = Scene(Document.create(width=48, height=32)).add(shape, replace(shape, id="second"),
        ObjectGroup(id="clipped", lifetime=Lifetime(.25, 1.5),
                    children=(replace(shape, id="third", path=VectorPath.rectangle(9, 11)),)))
    public = scene.to_portable()
    definitions = public["definitions"]
    assert isinstance(definitions, dict)
    shapes = definitions["shapes"]
    assert len(shapes) == 4
    assert shapes[0]["side"] == {"offset": [-2, 3], "color": 0x0b162100, "backColor": 0}
    assert shapes[0]["faceOpacity"] == .72
    draws = public["draws"]
    assert isinstance(draws, list)
    assert [item["group"]["draws"][0]["shapeRef"] for item in draws if "group" in item] == [1, 3]
    packed = describe(HookDrawResolver(scene), 60, 0, None, packed=True)
    assert isinstance(packed["vectorShapeData"], bytes)
    with PreparedPortableScene(packed) as binary, PreparedPortableScene(public) as named:
        assert binary.export_hook(start=.5, end=1) == named.export_hook(start=.5, end=1)
    target = tmp_path / "shapes.hook"
    scene.export(target)
    assert target.read_bytes() == compile_scene_hook(public)
    with pytest.raises(ValueError, match="packed vector shape bytes"):
        compile_scene_hook({**public, "vectorShapeData": [2]})


def test_shape_draw_stream_interleaves_masked_draws_and_preserves_layer_clocks():
    from struct import pack

    from kara_templater import PreparedPortableScene, compile_scene_hook

    mask = {"first": 0, "stop": 2, "planes": [
        {"x": 0, "y": 0, "width": 2, "height": 2, "pixels": bytes((20, 111, 43, 252))}
    ]}
    scene = {"width": 24, "height": 24, "end": 2, "draws": [mask],
             "definitions": {"shapes": [{"rectangle": [4, 6], "color": 0x7f154400}], "layerStacks": [[0]]},
             "motionLayers": [{"base": {"position": [2, 3]}}, {"base": {"opacity": .8}}]}
    plain = {"first": .25, "stop": 1.75, "clockStart": .125, "shapeRef": 0}
    expected = {**scene, "draws": [{**plain, "layerRefs": [0]}, mask, {**plain, "layerStack": [0, 1]}]}
    none = 0xffffffff
    records = b"".join(pack("<6I3d", i, 0, layer, stack, none, 0, .25, 1.75, .125)
                       for i, layer, stack in [(0, 0, none), (1, 1, 0)])
    with PreparedPortableScene({**scene, "shapeDrawData": records}) as a, PreparedPortableScene(expected) as b:
        assert a.export_hook() == b.export_hook()
        assert a.export_hook(start=.5, end=.75) == b.export_hook(start=.5, end=.75)
    with pytest.raises(ValueError, match="packed drawing bytes"):
        compile_scene_hook({**scene, "shapeDrawData": [1]})


def test_packed_motion_layers_share_clocks_and_recapture_each_base():
    from struct import pack

    from kara_templater import PreparedPortableScene, compile_scene_hook

    def record(before, schedule, x):
        return pack("<II9dII", before, schedule, x, 3, 1, 1, 0, 0, 0, 1, 0, 0xffffff, 0)

    program = {"type": "tween", "target": {"position": [17, 3]}}
    scene = {"width": 48, "height": 32, "end": 2, "definitions": {"animations": [program]},
             "draws": [{"first": 0, "stop": 2, "layerRefs": [i], "planes": [
                 {"x": 0, "y": 0, "width": 2, "height": 2, "pixels": bytes([100 + i] * 4)}]} for i in range(4)]}
    curve = [[0, 0], [.375, .125], [1, 1]]
    clips = [{"at": .25, "duration": .5, "motionRef": 0},
             {"at": .75, "duration": .75, "motionRef": 0, "curve": curve, "hold": False,
              "progressOffset": .125, "progressScale": .75}]
    inline = (record(0, 0xfffffffe, 1) + pack("<dI", .125, 2) + pack("<IIdd", 0, 0, .25, .5)
              + pack("<IIddddI", 0, 8 << 8 | 14, .75, .75, .125, .75, len(curve))
              + b"".join(pack("<dd", *k) for k in curve))
    named = [{"baseFrom": 0, "callsFrom": 0}]
    data = inline + record(1, 1, 9) + record(1, 0xffffffff, 4)
    packed = {**scene, "motionLayers": named, "motionLayerData": data}
    readable = {**scene, "motionLayers": [
        {"base": {"position": [1, 3]}, "timeline": {"origin": .125, "clips": clips}}, *named,
        {"base": {"position": [9, 3]}, "callsFrom": 1}, {"base": {"position": [4, 3]}}]}
    with PreparedPortableScene(packed) as binary, PreparedPortableScene(readable) as expected:
        assert binary.export_hook() == expected.export_hook()
        assert binary.export_hook(start=.875, end=1.375) == expected.export_hook(start=.875, end=1.375)
    for bad, error in [(data[:-1], "truncated"), (record(2, 0xffffffff, 0), "position"),
                       (record(0, 0, 1), "earlier"), (data[:96] + pack("<I", 0xffffffff), "clip count"),
                       (inline[:104] + pack("<I", 1 << 24) + inline[108:], "flags")]:
        with pytest.raises(ValueError, match=error):
            compile_scene_hook({**packed, "motionLayerData": bad})


def test_fragment_order_binds_local_geometry_masks_and_paint_key_tables():
    from kara_templater import (
        PreparedPortableScene,
        compile_scene_hook,
        compose_scene_fragments,
    )

    program = {"tint": {"wgsl": "fn shade(ink: vec4<f32>, ctx: KaraPaintContext, v: f32) -> vec4<f32> { return ink*v; }"}}
    canvas = {"width": 64, "height": 32, "end": 2, "materials": program}
    common = {"first": 0, "stop": 2}
    parts = []
    expanded = []
    for i in range(2):
        contour = [{"start": [0, 0], "segments": [[4 + i, 0], [6, 7 + i], [0, 8]], "closed": True}]
        keys = [[0, i], [1, 1 - i]]
        mask = {**common, "planes": [{"x": 10, "y": 2, "width": 2, "height": 2,
                                       "pixels": bytes((32, 127 + i, 63, 251))}]}
        group = {"first": .25, "stop": 1.5}
        shape = {"shape": "local", "color": 0xff928800 + i}
        clip = {"program": "tint", "arguments": [{"trackRange": [0, 2]}]}
        parts.append({**canvas, "definitions": {"shapes": [shape], "materialClips": [clip]},
                      "paths": {"local": contour}, "paintKeys": keys,
                      "draws": [{"group": {**group, "draws": [{**common, "shapeRef": 0, "materialRefs": [0]}]}}, mask]})
        expanded.append((contour, {"group": {**group, "draws": [
            {**common, "path": {**shape, "shape": str(i)}, "materials": [{"program": "tint", "arguments": [{"keys": keys}]}]}]}}, mask))
    flat = {**canvas, "paths": {str(i): r[0] for i, r in enumerate(expanded)},
            "draws": [expanded[1][1], expanded[0][1], expanded[0][2], expanded[1][2]]}
    source = compose_scene_fragments([compose_scene_fragments([parts[0]]), parts[1]], order=[1, 0, 0, 1])
    assert compile_scene_hook(source) == compile_scene_hook(flat)
    with PreparedPortableScene(source) as a, PreparedPortableScene(flat) as b:
        assert a.export_hook(start=1, end=1.75) == b.export_hook(start=1, end=1.75)
    ordered = compose_scene_fragments(parts, positions=[[12, 12], [2, 12]])
    assert compile_scene_hook(ordered) == compile_scene_hook(source)
    for positions, error in [
        ([[12, 11], [2, 12]], "nondecreasing"), ([[12], [2, 12]], "every expanded draw"),
        ([[1, 2]], "one position table"), ([[0, -1], [0, 0]], "painter position"),
    ]:
        with pytest.raises(ValueError, match=error):
            compile_scene_hook(compose_scene_fragments(parts, positions=positions))
    with pytest.raises(ValueError, match="either order"):
        compose_scene_fragments(parts, positions=[[1, 2], [3, 4]], order=[0, 0, 1, 1])
    with pytest.raises(ValueError, match="truncated"):
        compile_scene_hook(ordered[:-1])
    with pytest.raises(ValueError, match="must consume every draw"):
        compile_scene_hook(compose_scene_fragments(parts, order=[0, 1]))
    with pytest.raises(ValueError, match="invalid fragment draw order"):
        compile_scene_hook(compose_scene_fragments(parts, order=[0, 0, 0, 1]))
    with pytest.raises(ValueError, match="canvas dimensions differ"):
        compile_scene_hook(compose_scene_fragments([parts[0], {**parts[1], "width": 70}]))
    with pytest.raises(ValueError, match="conflicting material program"):
        compile_scene_hook(compose_scene_fragments([parts[0], {**parts[1], "materials": {"tint": {"wgsl": "other"}}}]))

def test_independent_fragment_groups_and_relocation_preserve_painter_neighbors():
    from kara_templater import SceneFragmentPlan

    passes = [("a", "rim"), ("b", "rim"), ("c", None), ("a", None),
              (None, "intro"), ("d", "intro"), ("b", None), ("c", None)]
    plan = SceneFragmentPlan(passes, workers=3)
    assert plan.groups == ((4, 5), (0, 1, 3, 6), (2, 7))
    assert plan.band_ends == (2, 2, 3, 4, 6, 6, 7, 8)
    assert plan.positions(plan.groups[1], [0, 2, 2], joins=[0]) == (0, 3, 3)
    assert plan.positions(plan.groups[1], [0], joins=[1]) is None
    assert plan.positions([0, 3, 6], [0]) is None
    assert plan.positions([1, 3, 6], [0]) is None
    assert plan.positions([], []) == ()
    assert SceneFragmentPlan(passes, workers=8, minimum_passes=4).groups == (tuple(range(8)),)
    for order, emitted, joins in (([2, 1], [], []), ([2], [1], []), ([2], [0], [0]),
                                  ([2, 7], [1, 0], []), ([8], [0], [])):
        with pytest.raises(ValueError, match="painter positions"):
            plan.positions(order, emitted, joins=joins)
    assert SceneFragmentPlan([], workers=2).groups == ((),)
