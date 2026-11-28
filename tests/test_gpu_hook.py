"""The delivery contract is FFmpeg alone, including a precise first/last frame."""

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
    from kara_templater.output.hook.clock import HookClock
    from kara_templater.output.hook.export import _HookRecordTable

    table = _HookRecordTable(HookClock(0, 1))
    table.values = array("f", [0]) * (2**24 + 1)
    curve = table.add(0.0, 0.5, 1.0)
    references = table.add(curve, 4 + curve, -4 - curve)
    direct, samples, knots = table.values[references : references + 3]
    assert direct == samples - 4 == -4 - knots == curve
    assert list(table.values[curve : curve + 3]) == [0.0, 0.5, 1.0]
    assert table.add(0.0, 0.5, 1.0) == curve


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


def _render_hook(scene, directory, *, fps=2, background="black", duration=1):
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
        scene.export_resources(output)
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
    actual = _render_hook(scene, tmp_path, fps=4)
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
        build(True).export(tmp_path / "sampled.hook", fps=20)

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


def test_contour_stroke_changes_width_around_both_sides_of_path(tmp_path, vulkan):
    from kara_templater import ShaderMotion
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
    Scene(Document.create(width=32, height=32)).add(node).export(
        tmp_path / "stroke.hook", fps=4
    )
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
    box = PathObject(id="a", path=VectorPath.rectangle(12, 12), lifetime=Lifetime(0, 2))
    scene.add(box)
    reference = tmp_path / "reference.hook"
    scene.export(reference, start=0, duration=0.5, fps=30)
    original = draws._coverage
    calls = []

    def record(*args):
        calls.append(1)
        return original(*args)

    monkeypatch.setattr(draws, "_coverage", record)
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


def test_group_rectangles_use_their_own_clock_and_cut_extrusion(tmp_path, vulkan):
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
    Scene(Document.create(width=64, height=48)).add(outer).export(
        tmp_path / "group.hook", fps=4, start=.5, duration=1.25,
    )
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
    original = hook._plane_record

    def record(table, atlas, draw, image, *args):
        masks.append(image[4])
        return original(table, atlas, draw, image, *args)

    monkeypatch.setattr(hook, "_plane_record", record)

    def play(name):
        scene.export(tmp_path / name, fps=10, start=0.2, duration=1.3)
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
            secondary_outline=SecondaryOutline(RED, 8), after_secondary_outline=SecondaryOutline(BLUE, 8),
            base_glow=Glow(BLUE, blur=16, border=12), glow=Glow(RED, blur=18, border=14),
        )
    scene = build_lyric_scene(doc, tracks=(Track(id="vocal", effects=(effects,)),))

    band_opacity_modes = set()
    partial_bands = set()
    original_paint = hook._BandedSpan.paint

    def record_band(band, table, *args):
        offset = original_paint(band, table, *args)
        band_opacity_modes.add(table.values[offset + 2])
        partial_bands.add(band.layout.orders)
        return offset

    monkeypatch.setattr(hook._BandedSpan, "paint", record_band)

    def play(name):
        scene.export(tmp_path / name, fps=20, start=0.25, duration=2)
        return subprocess.check_output([
            "ffmpeg", "-v", "error", "-init_hw_device", "vulkan=vk", "-f", "lavfi", "-i",
            "color=c=black:s=192x112:r=20", "-vf", f"libplacebo=custom_shader_path={name}:format=rgb24",
            "-frames:v", "40", "-threads", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
        ], cwd=tmp_path)

    packed = play("band.hook")
    monkeypatch.setattr(hook, "match_band", lambda *_: None)
    monkeypatch.setattr(hook, "visible_windows", lambda _keys, _origin, clock: ((clock.start, clock.end),))
    original = play("strips.hook")

    assert packed == original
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
        scene.export_continuous(hook, start=life.start, duration=1, source_fps=rate)
        return subprocess.check_output([
            "ffmpeg", "-v", "error", "-init_hw_device", "vulkan=vk", "-f", "lavfi",
            "-i", f"color=black:s={width}x{height}:r={rate}:d=1", "-vf",
            f"libplacebo=dithering=none:custom_shader_path={hook}:format=rgb24",
            "-pix_fmt", "rgb24", "-threads", "1", "-f", "rawvideo", "-",
        ])

    covered = []
    bounded = export._tiles_in_bounds

    def count_tiles(*args):
        tiles = tuple(bounded(*args))
        covered.append(len(tiles))
        return tiles

    monkeypatch.setattr(export, "_tiles_in_bounds", count_tiles)
    indexed = render("indexed.hook")
    full_count = (width // export._TILE) * (height // export._TILE)
    assert 0 < sum(covered) < len(covered) * full_count
    monkeypatch.setattr(export, "_tiles_in_bounds", lambda x0, y0, x1, y1, cols, rows, padding: range(cols * rows))
    assert render("all-tiles.hook") == indexed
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
