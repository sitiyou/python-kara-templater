"""Real Vulkan libplacebo pixel-level rendering regression tests."""

import shutil
import subprocess
from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

import pytest

from kara_templater import (
    BarsCue,
    Brush,
    ChapterCue,
    Color,
    ContourHighlight,
    CuePath,
    Document,
    DrawGradient,
    Extrusion,
    Glow,
    Gradient,
    Group,
    Icon,
    Keyframe,
    LyricCue,
    LyricEffect,
    LyricSegment,
    LyricSource,
    LyricSpan,
    LyricSymbol,
    LyricUnit,
    LyricWipe,
    MaterialClip,
    MeasuredGlyph,
    Motion,
    PaintInput,
    PathDraw,
    PathMorph,
    PostSweep,
    Rect,
    ScalePulse,
    Scanline,
    Scene,
    SecondaryOutline,
    ShaderMotion,
    ShaderPaint,
    SignalCue,
    StepWipeCue,
    StippleDissolve,
    StippleMotif,
    StippleVignette,
    StippleWake,
    SwitchHighlight,
    TextCue,
    TextDraw,
    Track,
    TransitionPreset,
    Vec2,
    VectorPath,
    VolumeCue,
    WipeCue,
    WipeHighlight,
    compile_hook,
    em,
    lerp_motion,
)

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
W, H = 640, 360
FRAME_BYTES = W * H * 3


@pytest.fixture(scope="module", autouse=True)
def _require_vulkan_libplacebo() -> None:
    if shutil.which("ffmpeg") is None:
        pytest.skip("FFmpeg is unavailable")
    proc = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-init_hw_device",
            "vulkan=vk",
            "-filter_hw_device",
            "vk",
            "-f",
            "lavfi",
            "-i",
            "color=c=0x10141c:s=64x64:r=24:d=0.1",
            "-vf",
            "format=rgba,hwupload,libplacebo,hwdownload,format=rgba,format=rgb24",
            "-frames:v",
            "1",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        check=False,
    )
    if proc.returncode:
        pytest.skip("FFmpeg with Vulkan libplacebo filter is unavailable")


def _render_frames(
    hook: Path | None, indices: Iterable[int], *, fps: int = 24
) -> dict[int, bytes]:
    """Play through the last requested frame and return RGB by zero-based index."""
    requested = sorted(set(indices))
    vf = "format=rgba,hwupload"
    if hook is not None:
        vf += f",libplacebo=custom_shader_path={hook}"
    else:
        vf += ",libplacebo"
    # The Hook clock uses the frame counter. Select after playback so it sees
    # every frame, but only transfer the pixels the assertions need to the CPU.
    select = "+".join(f"eq(n,{i})" for i in requested)
    vf += f",select='{select}',hwdownload,format=rgba,format=rgb24"
    dur = max(0.2, (requested[-1] + 3) / fps)
    raw = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-init_hw_device",
            "vulkan=vk",
            "-filter_hw_device",
            "vk",
            "-f",
            "lavfi",
            "-i",
            f"color=c=0x10141c:s={W}x{H}:r={fps}:d={dur:.2f}",
            "-vf",
            vf,
            "-frames:v",
            str(len(requested)),
            "-fps_mode",
            "passthrough",
            "-f",
            "rawvideo",
            "pipe:1",
        ]
    )
    assert len(raw) == len(requested) * FRAME_BYTES
    return {
        index: raw[i * FRAME_BYTES : (i + 1) * FRAME_BYTES]
        for i, index in enumerate(requested)
    }


def _render_frame(hook: Path | None, index: int = 0, *, fps: int = 24) -> bytes:
    return _render_frames(hook, (index,), fps=fps)[index]


def _diff_pixels(a: bytes, b: bytes) -> int:
    return sum(1 for i in range(0, len(a), 3) if a[i : i + 3] != b[i : i + 3])


def test_scene_rejects_right_edge_before_tile_lookup(tmp_path: Path):
    # Model the extra lane of an odd-width fragment quad with a visible pixel.
    # Use the first row so an unchecked x == width aliases a valid second row,
    # never the padding after the last row, even if the guard regresses.
    scene = Scene(width=W, height=H, fps=24, end=1).add(
        PathDraw(
            VectorPath.rectangle(W + 160, H + 140), 0, 1,
            position=Vec2(W / 2, H / 2), brush=Brush(Color(245, 60, 55)),
        )
    )
    source = scene.compile_hook()
    probe = source.replace(
        b", HOOKED_pos, time);",
        b", vec2(HOOKED_pos.x < 0.5 ? 0.999 : 1.0, 0.1), time);",
    )
    assert probe != source
    hook = tmp_path / "tile-edge.hook"
    hook.write_bytes(probe)
    pixels = _render_frame(hook)
    assert pixels[0] > 200
    assert pixels[-3] < 50


def test_dry_ink_preserves_the_fill_and_moves_with_the_draw(tmp_path: Path):
    scene = Scene(width=W, height=H, fps=24)
    panel = VectorPath.rectangle(144, 100)
    for index, clip in enumerate((
        scene.dry_ink(strength=0), scene.dry_ink(), scene.dry_ink(seed=2), scene.dry_ink(),
    )):
        scene.add(PathDraw(
            panel, 0, 1, position=Vec2(80 + 160 * index, 180),
            brush=Brush(Color(245, 135, 110)), materials=(clip,),
        ))
    scene.export(tmp_path / "ink.hook")
    frames = _render_frames(tmp_path / "ink.hook", (0, 2))

    def holes(frame: bytes, column: int) -> set[int]:
        return {
            W * y + x for y in range(132, 228) for x in range(10, 150)
            if frame[3 * (W * y + x + column * 160)] < 160
        }

    assert not holes(frames[0], 0)
    gaps = holes(frames[0], 1)
    assert 100 < len(gaps) < 1500
    assert len(gaps ^ holes(frames[0], 2)) > 100
    assert len(gaps ^ holes(frames[0], 3)) < 10
    assert len(gaps ^ holes(frames[2], 1)) < 10
    # Intact ink retains the authored colour.
    assert max(frames[0][1::3]) < 150


def test_radial_flare_reveals_the_whole_line_then_restores_the_wipe(tmp_path: Path):
    line = LyricSource("row", 1, 2, "MMMM", (
        LyricUnit(0, 2, (LyricSegment(1, 1.5, "mm"),)),
        LyricUnit(2, 4, (LyricSegment(1.5, 2, "mm"),)),
    ))
    track = Track(
        (line,), font="DejaVu Sans", rows=1, anchor="center", preview=1,
        size=70, color=Color(66, 30, 12), border=2,
        glow=Glow(Color(255, 255, 255), border=4, blur=3),
        highlight=WipeHighlight(color=Color(0, 160, 255)),
    )
    scene = Scene(width=W, height=H, fps=24)
    flare = scene.radial_flare(duration=1, center=Vec2(220, 180), radius=190)
    effect = LyricEffect(LyricSpan(), material=flare, clock="display")
    scene.add(replace(track, effects=(effect,))).export(tmp_path / "flare.hook")
    Scene(width=W, height=H, fps=24).add(track).export(tmp_path / "plain.hook")
    frames = _render_frames(tmp_path / "flare.hook", (0, 1, 11, 15, *range(24, 36)))
    plain = _render_frames(tmp_path / "plain.hook", range(24, 36))

    # The dark background dithers by a few levels. Even the halo must start hidden.
    assert max(frames[0]) < 32
    assert sum(v > 220 for v in frames[1][::3]) > 500
    gold = sum(r > 210 and g > 115 and b < 90 for r, g, b in zip(
        frames[11][::3], frames[11][1::3], frames[11][2::3], strict=True
    ))
    assert gold > 100
    assert _diff_pixels(frames[11], frames[15]) > 500
    assert all(frames[i] == plain[i] for i in range(24, 36))
    assert _diff_pixels(frames[24], frames[35]) > 500


def test_stipple_morph_keeps_backing_layers_and_uses_accent_alpha(tmp_path: Path):
    lines = (
        LyricSource(
            "from", 0.1, 0.5, "AB", (LyricUnit(0, 2, (LyricSegment(0.1, 0.5),)),)
        ),
        LyricSource(
            "to", 1.5, 1.9, "CD", (LyricUnit(0, 2, (LyricSegment(1.5, 1.9),)),)
        ),
    )
    track = Track(
        lines,
        rows=1,
        font="DejaVu Sans",
        size=72,
        anchor="center",
        preview=0,
        tail=0,
        color=Color(240, 240, 240),
        border=2,
        glow=Glow(Color(230, 20, 210), border=10, blur=7),
        after_glow=Glow(Color(25, 75, 255), border=10, blur=7),
        secondary_outline=SecondaryOutline(4, Color(35, 225, 35)),
        transitions=TransitionPreset(enter="none", exit="none"),
    )

    def render(alpha: int, shape: VectorPath | None = None) -> dict[int, bytes]:
        hook = tmp_path / f"stipple-{alpha}-{shape is not None}.hook"
        Scene(width=W, height=H, fps=24).add(track).morph_lines(
            "from",
            "to",
            style="stipple",
            accent=Color(255, 65, 20, alpha),
            particle_shape=shape,
        ).export(hook)
        return _render_frames(hook, (11, 12, 24, 35, 36))

    transparent = render(0)
    opaque = render(255)

    def backing_ink(frame: bytes) -> tuple[int, int]:
        glow = rim = 0
        for r, g, b in zip(frame[::3], frame[1::3], frame[2::3], strict=True):
            glow += min(r, b) > g + 20
            rim += g > max(r, b) + 55
        return glow, rim

    for intact, transition in [(11, 12), (36, 35)]:
        reference = backing_ink(transparent[intact])
        assert min(reference) > 100
        assert all(
            current > 0.9 * expected
            for current, expected in zip(
                backing_ink(transparent[transition]), reference, strict=True
            )
        )

    def warm_particles(frame: bytes) -> int:
        return sum(
            r > max(g, b) + 30
            for r, g, b in zip(frame[::3], frame[1::3], frame[2::3], strict=True)
        )

    assert warm_particles(transparent[24]) == 0
    assert warm_particles(opaque[24]) > 75
    shaped = render(255, VectorPath.rectangle(4, 1))
    assert shaped[11] == opaque[11]
    assert shaped[36] == opaque[36]
    assert 10 < warm_particles(shaped[24]) < warm_particles(opaque[24])
    assert _diff_pixels(shaped[24], opaque[24]) > 150


@pytest.mark.parametrize(("angle", "reverse"), [(45, False), (-45, True)])
def test_tilted_wipe_spends_the_note_on_ink(tmp_path: Path, angle: int, reverse: bool):
    # The empty corners of O's bounding box must not consume the beginning
    # or end of the note. Use a long note so even small timing errors show.
    line = LyricSource("round", 0.5, 2.5, "O", (LyricUnit(0, 1, (LyricSegment(0.5, 2.5),)),))
    track = Track(
        (line,), rows=1, font="DejaVu Sans", size=110, anchor="center",
        preview=0.5, tail=0.5, border=5, color=Color(255, 0, 0),
        highlight=WipeHighlight(Color(0, 255, 0), angle=angle, reverse=reverse),
    )
    hook = tmp_path / "angled.hook"
    Scene(width=W, height=H, fps=24, end=3).add(track).export(hook)
    frames = _render_frames(hook, (10, 15, 57, 62))

    def ink(frame: int, channel: int) -> int:
        return sum(v > 160 for v in frames[frame][channel::3])

    assert ink(10, 1) == ink(62, 0) == 0
    assert ink(15, 1) > 10
    assert ink(57, 0) > 10


def test_stipple_wake_crosses_the_whole_glyph_on_each_repeated_note(tmp_path: Path):
    line = LyricSource(
        "repeat", 0.25, 1.75, "H",
        (LyricUnit(0, 1, (LyricSegment(0.25, 0.75), LyricSegment(1.25, 1.75))),),
    )
    track = Track(
        (line,), rows=1, font="DejaVu Sans", size=100, anchor="center",
        preview=0, tail=0, transitions=TransitionPreset(enter="none", exit="none"),
        highlight=WipeHighlight(
            color=Color(225, 225, 225), pacing="notes",
            wake=StippleWake(
                colors=(Color(255, 45, 20),), density=4, spread=0.20, lifetime=0.16,
                particle_shape=VectorPath.rectangle(4, 2),
            ),
        ),
    )
    hook = tmp_path / "wake.hook"
    Scene(width=W, height=H, fps=24, end=2).add(track).export(hook)
    frames = _render_frames(hook, (10, 17, 25, 34, 41))

    def red_x(frame: bytes) -> list[int]:
        return [i % W for i, (r, g, b) in enumerate(zip(frame[::3], frame[1::3], frame[2::3], strict=True))
                if r > max(g, b) + 35]

    for early, late in ((10, 17), (34, 41)):
        left, right = red_x(frames[early]), red_x(frames[late])
        assert min(len(left), len(right)) > 10
        assert sum(right) / len(right) - sum(left) / len(left) > 18
    assert not red_x(frames[25])


def test_stipple_wake_uses_only_the_local_fill_front(tmp_path: Path):
    line = LyricSource(
        "duet", 0.2, 0.7, "H", (LyricUnit(0, 1, (LyricSegment(0.2, 0.7),)),),
    )
    gray = Color(200, 200, 200)
    track = Track(
        (line,), rows=1, font="DejaVu Sans", size=100, anchor="center", border=4,
        highlight=WipeHighlight(
            gray, reverse=True, angle=18,
            wake=StippleWake(colors=(Color(255, 30, 20),), lifetime=0.16),
        ),
        wipes=(
            LyricWipe(LyricSpan("duet"), 0.8, 1.2, gray),
            LyricWipe(LyricSpan("duet"), 1.5, 1.9, gray, target="outline"),
        ),
    )
    hook = tmp_path / "local-wake.hook"
    Scene(width=W, height=H, fps=24, end=2.1).add(track).export(hook)
    frames = _render_frames(hook, (12, 24, 42))

    def warm_ink(index: int) -> int:
        frame = frames[index]
        return sum(r > max(g, b) + 35 for r, g, b in zip(frame[::3], frame[1::3], frame[2::3], strict=True))

    assert warm_ink(12) == 0
    assert warm_ink(24) > 10
    assert warm_ink(42) == 0


def test_stipple_dissolve_follows_each_repeat_and_waits_for_the_front(tmp_path: Path):
    line = LyricSource(
        "repeat", 0.25, 1.75, "H",
        (LyricUnit(0, 1, (LyricSegment(0.25, 0.75), LyricSegment(1.25, 1.75))),),
    )
    track = Track(
        (line,), rows=1, font="DejaVu Sans", size=100, anchor="center",
        preview=0, tail=0.5, transitions=TransitionPreset(enter="none", exit="none"),
        color=Color(80, 80, 80),
        highlight=WipeHighlight(
            Color(240, 240, 240), pacing="notes", reverse=True,
            dissolve=StippleDissolve(
                delay=0.14, feather=0.09, density=2.0, lifetime=0.24,
                colors=(Color(255, 18, 12),), drift=Vec2(23, 50), spread=0.25,
                particle_shape=VectorPath.rectangle(3, 2),
            ),
        ),
    )
    hook = tmp_path / "dissolve-repeats.hook"
    Scene(width=W, height=H, fps=24, end=2.4).add(track).export(hook)
    frames = _render_frames(hook, (8, 15, 29, 39, 54))

    def dust(index: int) -> int:
        frame = frames[index]
        return sum(r > max(g, b) + 50 for r, g, b in zip(frame[::3], frame[1::3], frame[2::3], strict=True))

    assert dust(8) == 0
    assert dust(15) > 30
    assert dust(29) == 0
    assert dust(39) > 30
    assert dust(54) == 0


@pytest.mark.parametrize("focus", [False, True])
def test_stipple_dissolve_peels_the_blended_glow_and_leaves_particles(tmp_path: Path, focus: bool):
    from kara_templater import VariableBlur

    source = LyricSource("held", 0.25, 0.75, "H", (LyricUnit(0, 1, (LyricSegment(0.25, 0.75),)),))
    white = Color(238, 238, 238)
    plain = Track(
        (source,), rows=1, font="DejaVu Sans", size=100, anchor="center",
        preview=0, tail=0.8, transitions=TransitionPreset(enter="none", exit="none"),
        color=white, border=4, outline_color=Color(170, 140, 160),
        variable_blur=VariableBlur(((0, 0), (1, 3)), axis="uniform") if focus else None,
        glow=Glow(Color(28, 60, 255), border=8, blur=5),
        after_glow=Glow(Color(10, 255, 38), border=8, blur=5),
        highlight=WipeHighlight(white, feather=4),
    )
    dissolve = StippleDissolve(
        delay=0.24, feather=0.12, lifetime=0.6, density=1.4,
        colors=(Color(255, 25, 18),), drift=Vec2(44, -60),
    )
    altered = replace(plain, highlight=WipeHighlight(white, feather=4, dissolve=dissolve))

    def render(track: Track, name: str) -> dict[int, bytes]:
        hook = tmp_path / f"{name}.hook"
        Scene(width=W, height=H, fps=24, end=1.7).add(track).export(hook)
        return _render_frames(hook, (9, 29))

    original = render(plain, "plain-glow")
    peeled = render(altered, "peeled-glow")

    def visible(frame: bytes) -> tuple[int, int, int]:
        channels = zip(frame[::3], frame[1::3], frame[2::3], strict=True)
        gray = green = warm = 0
        for r, g, b in channels:
            gray += min(r, g, b) > 170
            green += g > max(r, b) + 35
            warm += r > max(g, b) + 50
        return gray, green, warm

    assert peeled[9] == original[9]
    intact, glow, _ = visible(original[29])
    remaining, remaining_glow, dust = visible(peeled[29])
    assert min(intact, glow) > 100
    assert remaining < intact // 20
    assert remaining_glow < glow // 20
    assert dust > 30


def test_stipple_vignette_moves_between_silhouettes_and_finishes_on_time(tmp_path: Path):
    vignette = StippleVignette(
        (
            StippleMotif(Icon("star", 80), 0., 0.8, transition=0.5, position=Vec2(-100, 0)),
            StippleMotif(VectorPath.rectangle(80, 64), 1.5, 2.2, position=Vec2(100, 0)),
        ),
        position=Vec2(W / 2, H / 2), ambient_dots=0,
        particle_shape=VectorPath.rectangle(4, 2),
    )
    hook = tmp_path / "vignette.hook"
    Scene(width=W, height=H, fps=24, end=2.5).add(vignette).export(hook)
    frames = _render_frames(hook, (12, 31, 40, 55))

    def particle_x(index: int) -> list[int]:
        return [i % W for i, r in enumerate(frames[index][::3]) if r > 100]

    for index, left, right in ((12, 140, 300), (31, 240, 440), (40, 400, 530)):
        pixels = particle_x(index)
        assert len(pixels) > 100
        assert left < sum(pixels) / len(pixels) < right
    assert not particle_x(55)


def test_extruded_text_and_paths_render_both_face_and_side(tmp_path: Path):
    brush = Brush(
        color=Color.hex("#00ffff"),
        extrusion=Extrusion(
            offset=Vec2(18, 20),
            color=Color.hex("#ff3020"),
            back_color=Color.hex("#802010"),
        ),
    )
    hook = tmp_path / "extrusion.hook"
    Scene(width=W, height=H).add(
        TextDraw("O", 0, 2, position=Vec2(140, 180), font="DejaVu Sans", size=100, brush=brush),
        PathDraw(VectorPath.rectangle(100, 80), 0, 2, position=Vec2(370, 120), brush=brush),
    ).export(hook)
    frame = _render_frame(hook)
    for first, stop in ((0, W // 2), (W // 2, W)):
        face_pixels = 0
        side_pixels = 0
        for y in range(H):
            for x in range(first, stop):
                i = (y * W + x) * 3
                r, g, b = frame[i : i + 3]
                face_pixels += min(g, b) > r + 100
                side_pixels += r > max(g, b) + 65
        assert face_pixels > 100
        assert side_pixels > 100


def test_count_ins_render_the_body_secondary_outline_on_all_five_presets(tmp_path: Path):
    presets = {"wipe": WipeCue, "signal": SignalCue, "volume": VolumeCue, "bars": BarsCue, "text": TextCue}
    line = LyricSource(
        "lead", 3, 4, "A", (LyricUnit(0, 1, (LyricSegment(3, 4),)),),
    )
    track = Track(
        source=(line,), size=34, font="sans-serif", border=2,
        secondary_outline=SecondaryOutline(width=5, color=Color.hex("#00ff00")),
        cues={kind: preset(steps=1, position=Vec2(40 + i * 110, 55))
              for i, (kind, preset) in enumerate(presets.items())},
        line_cues={line.id: tuple(LyricCue(kind, kind) for kind in presets)},
    )
    hook = tmp_path / "count-ins.hook"
    Scene(width=W, height=H).add(track).export(hook)
    frame = _render_frame(hook)
    for i, kind in enumerate(presets):
        left = 30 + i * 110
        green_pixels = 0
        for y in range(40, 110):
            for x in range(left, left + 88):
                offset = (y * W + x) * 3
                r, g, b = frame[offset:offset + 3]
                green_pixels += g > max(r, b) + 80
        assert green_pixels > 30, kind


def test_custom_wipe_cue_renders_both_paints_on_the_registered_shape(tmp_path: Path):
    line = LyricSource(
        "line", 0.75, 2, "A", (LyricUnit(0, 1, (LyricSegment(0.75, 2),)),),
    )
    preset = WipeCue(
        steps=1, step_duration_hint=0.75, size=80, shape=CuePath("stamp"), position=Vec2(40, 40),
        before=Color.hex("0000ff"), after=Color.hex("ff0000"),
    )
    scene = Scene(width=W, height=H, start=0.375, end=1).add(
        Track(source=(line,), border=0, cues={"stamp": preset},
              line_cues={line.id: (LyricCue("pickup", "stamp"),)})
    )
    scene.register_path("stamp", VectorPath.polygon(((0, 0), (1, 0), (0, 1))))
    hook = tmp_path / "custom-wipe.hook"
    scene.export(hook)
    frame = _render_frame(hook)

    def rgb(x, y):
        i = (y * W + x) * 3
        return frame[i:i + 3]

    r, _, b = rgb(60, 55)
    assert r > b + 80
    r, _, b = rgb(95, 50)
    assert b > r + 80
    assert rgb(105, 105) == rgb(135, 105)


def test_step_wipe_keeps_completed_symbols_visible_through_the_next_step(tmp_path: Path):
    line = LyricSource(
        "line", 2, 3, "A", (LyricUnit(0, 1, (LyricSegment(2, 3),)),),
    )
    preset = StepWipeCue(
        shape=CuePath("stripe"), steps=3, step_duration_hint=.5, size=40, advance=1.5,
        reserve=Vec2(180, 40), position=Vec2(40, 40), before=Color.hex("0000ff"), after=Color.hex("ff0000"),
    )
    scene = Scene(width=W, height=H, start=0.25, fps=24).add(
        Track(source=(line,), border=0, preview=2, cues={"stripes": preset},
              line_cues={line.id: (LyricCue("pickup", "stripes"),)})
    )
    scene.register_path("stripe", VectorPath.polygon(((0, 0), (1, 0), (1, 1), (0, 1))))
    hook = tmp_path / "step-wipe.hook"
    scene.export(hook)
    preview, active, cleared = _render_frames(hook, (0, 24, 43)).values()

    def rgb(frame, x):
        i = (60 * W + x) * 3
        return frame[i:i + 3]

    for x in (46, 74, 106):
        red, _, blue = rgb(preview, x)
        assert blue > red + 80
        red, _, blue = rgb(active, x)
        assert red > blue + 80
    for x in (134, 166, 194):
        red, _, blue = rgb(active, x)
        assert blue > red + 80
    assert rgb(cleared, 46) == rgb(cleared, 215)


def test_chapter_and_inline_cues_render_in_sequence_with_a_faded_lyric_entrance(tmp_path: Path):
    first, last = 2.0, 3.0
    source = LyricSource("intro", first, last, "A", (LyricUnit(0, 1, (LyricSegment(first, last),)),))
    green, red = Color(0, 255, 0), Color(255, 0, 0)
    chapter = WipeCue(steps=1, step_duration_hint=1, size=30, line_edge="above", before=green, after=green)
    inline = WipeCue(steps=1, step_duration_hint=.5, size=30, before=red, after=red)
    track = Track(
        (source,), rows=1, anchor="center", size=54, border=0, preview=.4,
        font="DejaVu Sans", color=Color(255, 255, 255),
        transitions=TransitionPreset(enter="fade", enter_duration=.4),
        chapter_cue=ChapterCue(chapter, placement="independent"),
        cues={"inline": inline}, line_cues={source.id: (LyricCue("inline", "inline", placement="inline"),)},
    )
    hook = tmp_path / "two-cues.hook"
    Scene(width=W, height=H, fps=24).add(track).export(hook)
    frames = _render_frames(hook, (round(t * 24) for t in (1, 1.875, 2.125)))

    def inks(t):
        frame = frames[round(t * 24)]
        pixels = tuple(zip(frame[::3], frame[1::3], frame[2::3], strict=True))
        return (
            sum(g > r + 90 and g > 100 for r, g, _ in pixels),
            sum(r > g + 90 and r > 100 for r, g, _ in pixels),
            sum(min(r, g, b) > 150 for r, g, b in pixels),
        )

    green, red, white = inks(1)
    assert green > 100 and red == white == 0
    green, red, white = inks(1.875)
    assert green == 0 and red > 100 and white > 100
    green, red, white = inks(2.125)
    assert green == red == 0 and white > 100


def test_default_scene_fps_renders_and_animates_in_vulkan(tmp_path: Path):
    ref = _render_frame(None, fps=60)
    doc = Document.load(EXAMPLES / "karaoke.ass")
    hook = tmp_path / "default_track.hook"
    # Default Scene() uses fps=60.0 so FFmpeg libplacebo renders without extra options.
    Scene(width=doc.width, height=doc.height).add(
        Track(
            source=doc,
            font="sans-serif",
            size=54.0,
            border=3.0,
            highlight=WipeHighlight(
                color=Color.hex("#f43f5e"),
                feather=12.0,
                pulse="utopia",
                scanline=Scanline(color=Color.hex("#ffffff"), strength=0.9),
            ),
            glow=Glow(color=Color.hex("#f43f5e"), border=4.0, blur=8.0, opacity=0.65),
            secondary_outline=SecondaryOutline(width=3.0, color=Color.hex("#1e1b4b")),
            gradient=Gradient(stops=((0.0, Color.hex("#ffffff")), (1.0, Color.hex("#dbeafe")))),
            transitions=TransitionPreset(enter="char_fade", exit="fade"),
        )
    ).export(hook)

    frames = _render_frames(hook, (20, 45, 75), fps=60)
    assert _diff_pixels(frames[45], ref) > 1000
    assert _diff_pixels(frames[20], frames[75]) > 1000


@pytest.mark.parametrize("vertical", [False, True])
def test_write_and_unwrite_trace_body_and_ruby_in_reverse_order(tmp_path: Path, vertical: bool):
    source = LyricSource("title", 1.25, 2.25, "OO", (
        LyricUnit(0, 1, (LyricSegment(1.25, 1.75, "o"),)),
        LyricUnit(1, 2, (LyricSegment(1.75, 2.25, "o"),)),
    ))
    track = Track(
        (source,), font="DejaVu Sans", size=86, ruby_size=36, rows=1, vertical=vertical,
        anchor="center", preview=1, tail=1, border=0, ruby_border=0,
        color=Color(255, 0, 0), highlight=SwitchHighlight(color=Color(0, 255, 0)),
        transitions=TransitionPreset(enter="write", exit="unwrite", enter_duration=1,
                                     exit_duration=1, stagger=0.5),
    )
    scene = Scene(width=W, height=H, fps=24, end=3.5).add(track)
    hook = tmp_path / "writing.hook"
    scene.export(hook)
    times = (0, 0.375, 0.5, 2.125, 3.125, 3.375)
    frames = _render_frames(hook, (round(t * 24) for t in times))
    line = scene.measure(track, {"line": LyricSpan(source.id)})["line"]
    cells = (*line.body, *line.ruby)
    assert [cell.text for cell in cells] == ["O", "O", "o", "o"]

    def ink(time, green=False):
        frame = frames[round(time * 24)]
        counts = []
        for cell in cells:
            assert cell.ink is not None
            x, y, w, h = cell.ink.to_list()
            pixels = (3 * (yy * W + xx) for yy in range(round(y), round(y + h))
                      for xx in range(round(x), round(x + w)))
            color, other = (1, 0) if green else (0, 1)
            counts.append(sum(frame[i + color] > frame[i + other] + 70 for i in pixels))
        return counts

    early, traced = ink(0.375), ink(0.5)
    assert [count > 0 for count in early] == [True, False, True, False]
    assert traced[0] > early[0] and traced[2] > early[2]
    full = ink(2.125, green=True)
    assert all(count > 20 for count in full)
    late = ink(3.125, green=True)
    assert [count > 0 for count in late] == [True, False, True, False]
    assert 0 < late[0] < full[0] and 0 < late[2] < full[2]
    assert frames[81] == frames[0]


def test_wgsl_shader_motion_and_paint_actually_render_and_move_in_vulkan(tmp_path: Path):
    ref = _render_frame(None)

    motion_wgsl = """
fn offset(p: f32, dist: f32) -> vec2<f32> {
    return vec2<f32>(p * dist, 0.0);
}
"""
    paint_wgsl = """
fn shade(base: vec4<f32>, ctx: KaraPaintContext, tint: vec3<f32>) -> vec4<f32> {
    return vec4<f32>(tint, base.a);
}
"""
    hook_a = tmp_path / "wgsl_a.hook"
    sc_a = Scene(width=W, height=H, start=0.0, end=2.0, fps=24.0)
    sc_a.register_motion(ShaderMotion(name="slide_x", wgsl=motion_wgsl, arity=1))
    sc_a.register_material(ShaderPaint(name="solid_tint", wgsl=paint_wgsl))
    sc_a.add(
        TextDraw(
            text="MOVE",
            start=0.0,
            end=2.0,
            position=Vec2(120.0, 180.0),
            font="sans-serif",
            size=56.0,
            brush=Brush(color=Color.hex("#ffffff"), border=2.0),
            motion=Motion.shader("slide_x", parameters=(320.0,)),
            materials=(
                MaterialClip(
                    program="solid_tint",
                    start=0.0,
                    end=2.0,
                    arguments=(PaintInput("tint", Color.hex("#22c55e")),),
                ),
            ),
        )
    )
    sc_a.export(hook_a)

    frames = _render_frames(hook_a, (2, 34))
    # Visible at both early and late frames AND moved significantly across screen (proving tile envelope + GPU WGSL).
    assert _diff_pixels(frames[2], ref) > 500
    assert _diff_pixels(frames[34], ref) > 500
    assert _diff_pixels(frames[2], frames[34]) > 1000

    # Keyframe lerp_motion also animates cleanly
    hook_b = tmp_path / "lerp.hook"
    Scene(width=W, height=H, start=0.0, end=2.0, fps=24.0).add(
        TextDraw(
            text="LERP",
            start=0.0,
            end=2.0,
            position=Vec2(120.0, 180.0),
            font="sans-serif",
            size=56.0,
            motion=lerp_motion(0.0, 2.0, from_pos=(120.0, 180.0), to_pos=(460.0, 180.0), easing="ease_in_out"),
        )
    ).export(hook_b)
    lframes = _render_frames(hook_b, (2, 34))
    assert _diff_pixels(lframes[2], ref) > 500
    assert _diff_pixels(lframes[2], lframes[34]) > 1000


def test_wgsl_offset_preserves_the_full_width_of_text(tmp_path: Path):
    text = TextDraw(
        "Sing in color", 0, 1, font="sans-serif", size=60, position=Vec2(W / 2, H / 2)
    )
    static = tmp_path / "text.hook"
    Scene(width=W, height=H).add(text).export(static)

    moving = tmp_path / "moving.hook"
    scene = Scene(width=W, height=H)
    scene.register_motion(ShaderMotion(
        "rise", "fn offset(p: f32) -> vec2<f32> { return vec2<f32>(0., -20. * p); }"
    ))
    scene.add(replace(text, motion=Motion.shader("rise"))).export(moving)
    # Compare the leftmost and rightmost visible ink at zero offset.
    def ink_extent(hook: Path) -> tuple[int, int]:
        frame = _render_frame(hook)
        columns = [i % W for i, red in enumerate(frame[::3]) if red > 180]
        return min(columns), max(columns)

    assert ink_extent(moving) == ink_extent(static)


def test_nested_group_motion_uses_shared_pivot_and_clock(tmp_path: Path):
    shape = VectorPath.rectangle(8, 8)
    left = PathDraw(
        shape, 0, 2, position=Vec2(-20, 0), brush=Brush(color=Color.hex("#ff0000")),
        motion=Motion((Keyframe(0.5), Keyframe(1, x=4))),
    )
    right = PathDraw(shape, 0.5, 2, position=Vec2(20, 0), brush=Brush(color=Color.hex("#00ff00")))
    pivot = Group(
        (left, right), motion=Motion((Keyframe(0.5), Keyframe(1, rotation=90, scale_x=2, scale_y=2)))
    )
    scene = Scene(width=W, height=H, fps=8, end=2)
    scene.register_motion(ShaderMotion(
        "drift", "fn offset(p: f32) -> vec2<f32> { return vec2<f32>(32.0 * p, 0.0); }"
    ))
    scene.add(Group(
        (pivot,), start=0.5, end=1.5, position=Vec2(320, 180), motion=Motion.shader("drift")
    ))
    hook = tmp_path / "group.hook"
    scene.export(hook)
    with scene.prepare() as prepared:
        assert prepared.export_hook() == hook.read_bytes()
    frames = _render_frames(hook, (3, 4, 8, 12), fps=8)

    def channel(frame: int, x: int, y: int, rgb: int) -> int:
        return frames[frame][(y * W + x) * 3 + rgb]

    assert channel(3, 300, 180, 0) < 64  # before the group appears
    assert channel(4, 300, 180, 0) > 200
    assert channel(4, 340, 180, 1) > 200
    # Halfway through the group shader, both centres have moved 16 px right.
    # Group rotation and scale also rotate and scale the red child's own 4 px offset.
    assert channel(8, 336, 148, 0) > 200
    assert channel(8, 336, 220, 1) > 200
    assert channel(8, 300, 180, 0) < 64
    assert channel(12, 352, 220, 1) < 64  # after the group disappears


def test_contour_highlight_colors_ink_progressively_and_holds_it(tmp_path: Path):
    line = LyricSource("line", 0.5, 2, "OO", (
        LyricUnit(0, 1, (LyricSegment(0.5, 1.5, "oo"),)),
        LyricUnit(1, 2, (LyricSegment(1.5, 2),)),
    ))
    track = Track(
        (line,), font="DejaVu Sans", size=90, rows=1, anchor="center",
        color=Color(255, 0, 0), highlight=ContourHighlight(Color(0, 255, 255)),
        preview=0.45, tail=0.4, border=0,
    )
    scene = Scene(width=W, height=H, fps=24, end=2.4).add(track)
    measured = scene.measure(track, {"line": LyricSpan(line.id)})["line"]
    left, right = measured.body
    first_ruby, second_ruby = measured.ruby
    hook = tmp_path / "contour-highlight.hook"
    with scene.prepare() as prepared:
        hook.write_bytes(prepared.export_hook(start=0.25, end=2.4))
    frames = _render_frames(hook, (3, 12, 18, 19, 24, 31, 32, 36, 45))

    def sung(frame: int, glyph: MeasuredGlyph) -> set[int]:
        ink = glyph.ink
        assert ink is not None
        pixels = frames[frame]
        return {
            i for y in range(round(ink.top), round(ink.bottom))
            for i in range(3 * (y * W + round(ink.left)), 3 * (y * W + round(ink.right)), 3)
            if pixels[i+1] > 160 and pixels[i] < 100
        }

    assert not sung(3, left) and not sung(3, right)
    early, middle, late, complete = (sung(frame, left) for frame in (12, 18, 24, 31))
    assert 150 < len(early) < len(middle) < len(late) < len(complete)
    assert early <= middle <= late <= complete
    assert not sung(24, right)
    assert len(sung(36, left)) == len(sung(45, left)) == len(complete)
    assert 150 < len(sung(36, right)) < len(sung(45, right))

    assert not sung(3, first_ruby) and not sung(12, second_ruby)
    assert 30 < len(sung(12, first_ruby)) < len(sung(19, first_ruby))
    assert len(sung(19, first_ruby)) == len(sung(45, first_ruby))
    assert 30 < len(sung(24, second_ruby)) < len(sung(32, second_ruby))
    assert len(sung(32, second_ruby)) == len(sung(45, second_ruby))


def test_contour_scanline_width_softness_strength_and_reading_routing(tmp_path: Path):
    line = LyricSource("line", 0.5, 2, "OO", (
        LyricUnit(0, 1, (LyricSegment(0.5, 1.5, "o"),)),
        LyricUnit(1, 2, (LyricSegment(1.5, 2),)),
    ))
    wide = Scanline(Color(0, 255, 0), width=em(.42), softness=0)
    settings = (
        replace(wide, width=8),
        wide,
        replace(wide, softness=em(.21)),
        replace(wide, reading_only=True),
        replace(wide, color=Color(0, 255, 0, 128), strength=.5),
    )
    tracks = tuple(
        Track((line,), font="DejaVu Sans", size=55, ruby_size=26, rows=1, anchor="center",
              region=Rect(i % 4 * 160, i // 4 * 180, 160, 180), border=0, ruby_border=0,
              color=Color(90, 90, 90), highlight=ContourHighlight(Color(20, 20, 190), scanline),
              preview=.45, tail=.36)
        for i, scanline in enumerate(settings)
    )
    scene = Scene(width=W, height=H, fps=24, end=2.4).add(*tracks)
    measured = [scene.measure(track, {
        "first": LyricSpan(line.id).slice(0, 1), "second": LyricSpan(line.id).slice(1, 2),
    }) for track in tracks]
    hook = scene.export(tmp_path / "contour-scanline.hook")
    frames = _render_frames(hook, (22, 42, 51))

    def greens(frame: int, ink: Rect, minimum: int) -> int:
        pixels = frames[frame]
        count = 0
        for y in range(round(ink.top), round(ink.bottom)):
            for x in range(round(ink.left), round(ink.right)):
                i = (y * W + x) * 3
                r, g, _ = pixels[i:i+3]
                count += g >= minimum and g - r > 20
        return count

    boxes = [m["first"].body_ink_bounds() for m in measured]
    assert 0 < greens(22, boxes[0], 185) < greens(22, boxes[1], 185)
    assert 0 < greens(22, boxes[2], 185) < greens(22, boxes[1], 185)
    assert greens(22, boxes[4], 105) > 0 and greens(22, boxes[4], 185) == 0
    ruby = measured[3]["first"].ruby[0].ink
    assert ruby is not None and greens(22, ruby, 185) > 0
    assert greens(22, boxes[3], 105) == 0
    assert greens(42, measured[3]["second"].body_ink_bounds(), 185) > 0
    assert greens(51, ruby, 105) == 0


def test_path_morph_interpolates_geometry_and_holes_in_a_clipped_window(tmp_path: Path):
    hole = VectorPath.polygon([(-12, -12), (-12, 12), (12, 12), (12, -12)])
    source = VectorPath(VectorPath.circle(45).contours + hole.contours)
    target = VectorPath(VectorPath.rectangle(96, 96).contours + hole.contours).translate(240, 0)
    scene = Scene(width=W, height=H, fps=24).add(
        Group((PathMorph(source, target, 1, 2, easing="linear"),), position=Vec2(160, 180))
    )
    # The first exported frame is already halfway through the original morph.
    hook = tmp_path / "transform.hook"
    with scene.prepare() as prepared:
        hook.write_bytes(prepared.export_hook(start=1.5, end=2))
    frames = _render_frames(hook, (0, 6, 11))

    def red(frame: bytes, x: int, y: int) -> int:
        return frame[(y * W + x) * 3]

    for frame, center in ((frames[0], 280), (frames[6], 340), (frames[11], 390)):
        assert red(frame, center, 180) < 64  # the moving hole
        assert red(frame, center + 16, 180) > 220
        assert red(frame, center + 55, 180) < 64
        assert red(frame, 170, 150) < 64  # no ghost of the starting shape
    # The circle starts at its right edge; the square starts at its top-left
    # corner. Connecting those anchors makes the halfway silhouette narrower.
    assert red(frames[0], 306, 180) < 64
    assert red(frames[6], 366, 180) > 220
    assert frames[11][((180 + 42) * W + 390 + 42) * 3] > 220  # square corner


@pytest.mark.parametrize("automatic", [False, True])
def test_row_morph_keeps_body_and_ruby_outline_in_the_display_gap(tmp_path: Path, automatic: bool):
    def line(name, text, ruby, start):
        unit = LyricUnit(0, 1, (LyricSegment(start, start + 0.6, ruby),))
        return LyricSource(name, start, start + 0.6, text, (unit,))

    # A saturated outline is easy to distinguish from the white face and dark background.
    track = Track(
        source=(line("out", "O", "o", 1), line("in", "D", "d", 2.4)),
        font="DejaVu Sans", size=70, ruby_size=35, border=5, ruby_border=3,
        outline_color=Color(0, 255, 0), rows=1, anchor="center", lane_gap=0.4,
        preview=1, tail=2, transitions=TransitionPreset(enter="none", exit="none"),
    )
    if automatic:
        track = replace(track, transitions=TransitionPreset(enter="fade", exit="fade", morph=0.4))
    scene = Scene(width=W, height=H, end=4, fps=24).add(track)
    if not automatic:
        scene.morph_lines("out", "in")
    rows = scene.layout().tracks[0].lines
    first, stop = rows[0].display[1], rows[1].display[0]
    split_y = round(rows[0].origin.y)
    hook = tmp_path / "row-morph.hook"
    scene.export(hook)
    times = (first - 0.05, first + 0.05, (first + stop) / 2, stop - 0.05, stop + 0.05)
    frames = _render_frames(hook, (round(t * 24) for t in times))
    for frame in frames.values():
        for strip in (frame[:3 * W * split_y], frame[3 * W * split_y:]):
            assert sum(g > 100 and g > r + 40 and g > b + 40
                       for r, g, b in zip(strip[::3], strip[1::3], strip[2::3], strict=True)) > 40


@pytest.mark.parametrize("automatic", [False, True])
@pytest.mark.parametrize("transform_mismatches", [False, True])
def test_shape_matching_moves_the_common_glyph_and_handles_mismatches(
    tmp_path: Path, automatic: bool, transform_mismatches: bool,
):
    def line(name: str, text: str, start: float) -> LyricSource:
        return LyricSource(
            name, start, start + 0.4, text,
            (LyricUnit(0, len(text), (LyricSegment(start, start + 0.4),)),),
        )

    before, after = ("ABD", "CDA") if transform_mismatches else ("AB", "CA")
    track = Track(
        source=(line("out", before, 0.5), line("in", after, 2.4)),
        font="DejaVu Sans", size=100, rows=1, anchor="center", preview=0.2, tail=0.2,
        color=Color(255, 255, 255), border=0,
        symbols={
            "A": LyricSymbol(VectorPath.circle(0.22)),
            "B": LyricSymbol(VectorPath.rectangle(0.60, 0.42)),
            "C": LyricSymbol(VectorPath.rectangle(0.22, 0.42)),
            "D": LyricSymbol(VectorPath.polygon([(-0.2, 0.2), (0, -0.2), (0.2, 0.2)])),
        },
        transitions=TransitionPreset(
            enter="none", exit="none", morph=0.8 if automatic else None,
            morph_matching="shape" if automatic else "order",
            morph_transform_mismatches=automatic and transform_mismatches,
        ),
    )
    scene = Scene(width=W, height=H, end=3, fps=24).add(track)
    if not automatic:
        scene.morph_lines("out", "in", matching="shape", transform_mismatches=transform_mismatches)
    rows = scene.layout().tracks[0].lines
    middle_frame = round((rows[0].display[1] + rows[1].display[0]) * 12)
    spans = scene.measure(track, {
        "shared_from": LyricSpan.text("out", "A"),
        "shared_to": LyricSpan.text("in", "A"),
        "outgoing": LyricSpan.text("out", "B"),
        "incoming": LyricSpan.text("in", "C"),
    })
    outgoing = spans["outgoing"].body_ink_bounds().center
    incoming = spans["incoming"].body_ink_bounds().center
    a = spans["shared_from"].body_ink_bounds().center
    b = spans["shared_to"].body_ink_bounds().center
    assert b.x - a.x > 80

    hook = scene.export(tmp_path / "matching.hook")
    frame = _render_frame(hook, middle_frame)

    def red(x: float, y: float) -> int:
        return frame[(round(y) * W + round(x)) * 3]

    assert red((a.x + b.x) / 2, (a.y + b.y) / 2) > 240
    if transform_mismatches:
        center = (outgoing.x + incoming.x) / 2
        assert red(center, (outgoing.y + incoming.y) / 2) > 240
        assert red(center - 15, (outgoing.y + incoming.y) / 2) > 240
        assert red(incoming.x, incoming.y) < 50
    else:
        assert 75 < red(outgoing.x, outgoing.y) < 210
        assert 75 < red(incoming.x, incoming.y) < 210


def test_independent_fill_and_outline_wipes_use_separate_times(tmp_path: Path):
    text = "OO"
    source = LyricSource(
        "duet", 0.25, 0.85, text,
        (LyricUnit(0, len(text), (LyricSegment(0.25, 0.85),)),),
    )
    selected = LyricSpan(line="duet")
    track = Track(
        source=(source,), rows=1, anchor="center", size=105, border=7, tail=0,
        font="DejaVu Sans", color=Color(230, 230, 230), outline_color=Color(55, 55, 55),
        highlight=WipeHighlight(Color(230, 230, 230)),
        wipes=(
            LyricWipe(selected, 0.25, 0.85, Color(255, 20, 20)),
            LyricWipe(selected, 0.55, 1.15, Color(20, 255, 20), target="outline"),
        ),
    )
    scene = Scene(width=W, height=H, end=1.4, fps=24).add(track)
    lines = scene.layout().tracks[0].lines
    assert lines[0].display[1] == pytest.approx(1.15 + 0.02)
    hook = tmp_path / "duet.hook"
    scene.export(hook)
    frames = _render_frames(hook, (11, 17, 27))

    def counts(frame: bytes) -> tuple[int, int]:
        rgb = zip(frame[::3], frame[1::3], frame[2::3], strict=True)
        red = green = 0
        for r, g, b in rgb:
            red += r > 130 and r > g + 50 and r > b + 50
            green += g > 130 and g > r + 50 and g > b + 50
        return red, green

    before_outline = counts(frames[11])
    overlap = counts(frames[17])
    complete = counts(frames[27])
    assert before_outline[0] > 50 and before_outline[1] == 0
    assert complete[0] > overlap[0] > before_outline[0]
    assert complete[1] > overlap[1] > 50


def test_independent_wipe_sweeps_across_multiple_lyric_units_sequentially(tmp_path: Path):
    source = LyricSource(
        "duet",
        0.2,
        1.1,
        "OOO",
        (
            LyricUnit(0, 1, (LyricSegment(0.2, 0.5),)),
            LyricUnit(1, 2, (LyricSegment(0.5, 0.8),)),
            LyricUnit(2, 3, (LyricSegment(0.8, 1.1),)),
        ),
    )
    selected = LyricSpan(line="duet")
    track = Track(
        source=(source,),
        rows=1,
        anchor="center",
        size=96,
        border=6,
        tail=0.4,
        font="DejaVu Sans",
        color=Color(230, 230, 230),
        outline_color=Color(55, 55, 55),
        highlight=WipeHighlight(Color(230, 230, 230)),
        wipes=(
            LyricWipe(selected, 0.4, 1.0, Color(255, 20, 20)),
            LyricWipe(selected, 0.7, 1.3, Color(20, 255, 20), target="outline"),
        ),
    )
    scene = Scene(width=W, height=H, end=1.5, fps=24).add(track)
    boxes = scene.measure(
        track,
        {
            "first": LyricSpan("duet").slice(0, 1),
            "last": LyricSpan("duet").slice(2, 3),
        },
    )
    hook = tmp_path / "duet-multi-unit.hook"
    scene.export(hook)
    frames = _render_frames(hook, (13, 20, 32))

    def counts(frame: bytes, ink: Rect) -> tuple[int, int]:
        red = green = 0
        for y in range(max(0, round(ink.top) - 8), min(H, round(ink.bottom) + 8)):
            for x in range(max(0, round(ink.left) - 8), min(W, round(ink.right) + 8)):
                i = (y * W + x) * 3
                r, g, b = frame[i : i + 3]
                red += r > 130 and r > g + 50 and r > b + 50
                green += g > 130 and g > r + 50 and g > b + 50
        return red, green

    first_box = boxes["first"].body_ink_bounds()
    last_box = boxes["last"].body_ink_bounds()
    # Early in the fill wipe: only the first unit is swept, not the last unit.
    assert counts(frames[13], first_box)[0] > 40
    assert counts(frames[13], last_box)[0] == 0
    # Early in the outline wipe: only the first unit has green outline, not the last unit.
    assert counts(frames[20], first_box)[1] > 40
    assert counts(frames[20], last_box)[1] == 0
    # After both sweeps finish, the last unit has both red fill and green outline.
    end_red, end_green = counts(frames[32], last_box)
    assert end_red > 80 and end_green > 80


@pytest.mark.parametrize(
    "strength,feather,contour,focus",
    [
        pytest.param(1.0, 0, False, False, id="paired"),
        pytest.param(0.92, 0, False, False, id="translucent"),
        pytest.param(1.0, 6, False, False, id="feathered-strips"),
        pytest.param(0.92, 6, False, False, id="feathered-overlay"),
        pytest.param(0.92, 0, True, False, id="contour"),
        pytest.param(1.0, 0, True, True, id="variable-blur-contour"),
        pytest.param(1.0, 6, False, True, id="variable-blur-overlay"),
    ],
)
def test_scanline_preserves_glyph_outline_color(
    tmp_path: Path, strength: float, feather: float, contour: bool, focus: bool
):
    from kara_templater import VariableBlur

    face = Color(80, 80, 80)
    band = Scanline(Color(255, 255, 0), width=42, softness=4, strength=strength)
    source = LyricSource(
        "band",
        0.2,
        1.0,
        "O",
        (LyricUnit(0, 1, (LyricSegment(0.2, 1.0),)),),
    )
    track = Track(
        source=(source,),
        rows=1,
        anchor="center",
        size=110,
        border=8,
        variable_blur=VariableBlur(((0, 0), (1, 1)), axis="uniform") if focus else None,
        tail=0.2,
        font="DejaVu Sans",
        color=face,
        outline_color=Color(20, 40, 255),
        highlight=ContourHighlight(face, band)
        if contour
        else WipeHighlight(face, feather=feather, scanline=band),
    )
    hook = tmp_path / "scanline-outline.hook"
    Scene(width=W, height=H, end=1.2, fps=24).add(track).export(hook)
    frames = _render_frames(hook, (3, 14))

    def counts(frame: bytes) -> tuple[int, int]:
        yellow = blue = 0
        for r, g, b in zip(frame[::3], frame[1::3], frame[2::3], strict=True):
            yellow += r > 160 and g > 160 and b < 80
            blue += b > 150 and b > r + 80 and b > g + 60
        return yellow, blue

    before_yellow, before_blue = counts(frames[3])
    mid_yellow, mid_blue = counts(frames[14])
    assert before_yellow == 0 and before_blue > 400
    assert mid_yellow > 150
    # Outline pixels stay intact while the scanline passes across the face.
    assert mid_blue >= before_blue * 0.95


def test_independent_wipes_drive_backing_and_one_scanline_without_retiming_the_pulse(tmp_path: Path):
    source = LyricSource(
        "duet", 0.2, 0.7, "O", (LyricUnit(0, 1, (LyricSegment(0.2, 0.7),)),),
    )
    selected = LyricSpan("duet")
    blue, magenta, yellow = Color(0, 0, 255), Color(255, 0, 255), Color(255, 255, 0)
    track = Track(
        (source,), rows=1, anchor="center", size=100, border=4, tail=.4,
        font="DejaVu Sans", color=Color(70, 70, 70), outline_color=Color(55, 55, 55),
        after_glow=Glow(blue, border=18, blur=2),
        secondary_outline=SecondaryOutline(7, Color(30, 30, 30)),
        after_secondary_outline=SecondaryOutline(7, magenta),
        highlight=WipeHighlight(Color(200, 200, 200), feather=6, pulse=ScalePulse(peak=1.2),
                                scanline=Scanline(yellow, width=9, softness=0)),
        wipes=(
            LyricWipe(selected, .8, 1.3, Color(255, 0, 0)),
            LyricWipe(selected, 1.4, 1.9, Color(0, 255, 0), target="outline"),
        ),
    )
    hook = tmp_path / "local-layers.hook"
    Scene(width=W, height=H, fps=24).add(track).export(hook)
    frames = _render_frames(hook, (round(t * 24) for t in (.45, .75, 1, 1.65)))

    def inks(t):
        frame = frames[round(t * 24)]
        pixels = tuple(zip(frame[::3], frame[1::3], frame[2::3], strict=True))
        return (
            sum(b > max(r, g) + 80 for r, g, b in pixels),
            sum(min(r, b) > g + 100 for r, g, b in pixels),
            sum(min(r, g) > b + 100 for r, g, b in pixels),
        )

    assert inks(.45) == (0, 0, 0)
    blue, magenta, yellow = inks(1.0)
    assert blue > 100 and magenta == 0 and yellow > 20
    blue, magenta, yellow = inks(1.65)
    assert blue > 100 and magenta > 100 and yellow == 0
    # The note still changes the silhouette before either independent highlight starts.
    assert _diff_pixels(frames[round(.45 * 24)], frames[round(.75 * 24)]) > 500


def test_sung_accent_selects_independent_body_and_ruby_ranges(tmp_path: Path):
    from kara_templater import LyricEffect, LyricSpan

    unit = LyricUnit(0, 2, (LyricSegment(0.3, 0.6, "a"), LyricSegment(0.6, 0.9, "b")))
    line = LyricSource("word", 0.3, 0.9, "AB", (unit,))
    track = Track(
        source=(line,), font="DejaVu Sans", size=60, ruby_size=32, rows=1,
        tail=1, highlight=WipeHighlight(color=Color(255, 255, 0)),
        after_gradient=Gradient(((0, Color(255, 255, 0)), (1, Color(220, 200, 0)))),
        effects=tuple(LyricEffect(span, target=role, sung_fill=Color(255, 0, 255),
                                  sung_outline=Color(100, 0, 80))
                      for span, role in ((LyricSpan.text("word", "A"), "body"),
                                         (LyricSpan("word").with_reading("b"), "ruby"))),
        transitions=TransitionPreset(enter="none", exit="none"),
    )
    scene = Scene(width=W, height=H, end=1.3, fps=24).add(track)
    hook = tmp_path / "accent.hook"
    scene.export(hook)
    frames = _render_frames(hook, (3, 24))
    def colored_pixels(frame, cell):
        assert cell.ink is not None
        x, y, w, h = cell.ink.to_list()
        left, top = round(x), round(y)
        total = 0
        for yy in range(top, top + round(h)):
            for xx in range(left, left + round(w)):
                offset = 3 * (yy * W + xx)
                r, g, b = frame[offset:offset + 3]
                total += r > 140 and b > 140 and g < 100
        return total

    word = scene.measure(track, {"word": LyricSpan("word")})["word"]
    cells = word.body + word.ruby
    assert [c.text for c in cells] == ["A", "B", "a", "b"]
    assert all(colored_pixels(frames[3], c) == 0 for c in cells)
    assert [colored_pixels(frames[24], c) > 10 for c in cells] == [True, False, False, True]


def test_phrase_material_and_fragment_motion_preserve_unselected_ink(tmp_path: Path):
    from kara_templater import FragmentClip, LyricEffect, LyricFragment, LyricSpan

    line = LyricSource(
        "lead",
        0.5,
        2,
        "A   B",
        (
            LyricUnit(0, 1, (LyricSegment(0.5, 1, "a"),)),
            LyricUnit(1, 5, (LyricSegment(1, 2),)),
        ),
    )
    track = Track(
        source=(line,),
        size=60,
        font="DejaVu Sans",
        rows=1,
        highlight=WipeHighlight(Color.hex("#85cff0"), feather=5),
    )
    span = LyricSpan.text("lead", "A")
    tint = ShaderPaint(
        "tint",
        "fn shade(v:vec4<f32>, c:KaraPaintContext)->vec4<f32>{return vec4<f32>(1.,c.progress,0.,v.a);}",
    )
    mask = ShaderPaint(
        "half",
        """fn shade(v: vec4<f32>, c: KaraPaintContext, side: f32) -> vec4<f32> {
        let projected = c.local.y * -0.25 + c.local.x;
        return vec4<f32>(v.rgb, v.a * select(0., 1., (projected < 20.) == (side < 0.)));
    }""",
    )
    pieces = tuple(
        LyricFragment(
            MaterialClip("half", arguments=(side,), target="all"),
            Motion((Keyframe(0), Keyframe(0.4, x=side * 14, y=-16))),
        )
        for side in (-1.0, 1.0)
    )

    def render(name, indices, *effects):
        scene = Scene(width=W, height=H, fps=8).add(replace(track, effects=effects))
        scene.register_material(tint)
        scene.register_material(mask)
        path = tmp_path / (name + ".hook")
        scene.export(path)
        return _render_frames(path, indices, fps=8)

    plain = render("plain", (2, 6, 7))
    colored = render("colored", (2, 6, 7), LyricEffect(span, material=MaterialClip("tint")))
    shards = render(
        "pieces", range(11), LyricEffect(span, material=MaterialClip("tint"), fragments=pieces)
    )
    clipped_pieces = tuple(
        replace(piece, mask=None, clip=FragmentClip(
            Vec2(1, -0.25), minimum=20 if side > 0 else None,
            maximum=20 if side < 0 else None,
        ))
        for piece, side in zip(pieces, (-1, 1), strict=True)
    )
    assert shards == render(
        "geometric-pieces", range(11), LyricEffect(span, material=MaterialClip("tint"), fragments=clipped_pieces)
    )
    assert plain[2] == colored[2] == shards[2]
    assert _diff_pixels(plain[6], colored[6]) > 100
    assert _diff_pixels(colored[7], shards[7]) > 100
    # Only A and its reading are selected. Locate B from the track layout.
    geometry = Scene(width=W, height=H).add(track).measure(track, {"other": LyricSpan.text("lead", "B")})
    [glyph] = geometry["other"].body
    left = round(glyph.origin.x) - 4
    for y in range(H):
        band = slice((y * W + left) * 3, ((y + 1) * W) * 3)
        assert plain[7][band] == colored[7][band] == shards[7][band]


def test_lyric_material_follows_wipe_even_with_the_same_waiting_and_sung_color(tmp_path: Path):
    from kara_templater import LyricEffect, LyricSpan

    line = LyricSource("lead", 0.5, 2.5, "HH", (
        LyricUnit(0, 1, (LyricSegment(0.5, 1.5),)),
        LyricUnit(1, 2, (LyricSegment(1.5, 2.5),)),
    ))
    white = Color.hex("#ffffff")
    track = Track(
        source=(line,), font="DejaVu Sans", size=88, rows=1, border=0,
        color=white, highlight=WipeHighlight(white, feather=18),
        transitions=TransitionPreset(enter="none", exit="none"), tail=1,
    )
    span = LyricSpan("lead")
    tint = ShaderPaint(
        "tint",
        "fn shade(v:vec4<f32>, c:KaraPaintContext)->vec4<f32>{return vec4<f32>(1.,0.,0.,v.a);}",
    )

    def render(name, effects):
        scene = Scene(width=W, height=H, fps=8).add(replace(track, effects=effects))
        scene.register_material(tint)
        return _render_frames(scene.export(tmp_path / f"{name}.hook"), (1, 8, 21), fps=8)

    plain = render("plain", ())
    full = render("full", (LyricEffect(span, material=MaterialClip("tint"), clock="span"),))
    swept = render("swept", (LyricEffect(span, material=MaterialClip("tint", wipe_mix=0), clock="span"),))
    tinted = render("onset", (LyricEffect(span, material=MaterialClip("tint", wipe_mix=.49), clock="span"),))

    assert plain[1] == full[1] == swept[1] == tinted[1]
    assert swept[21] == tinted[21] == full[21]
    def pixels(frames):
        frame = frames[8]
        return zip(frame[::3], frame[1::3], frame[2::3], strict=True)

    waiting = feathered = 0
    for base, red, wiped, onset in zip(*(pixels(arm) for arm in (plain, full, swept, tinted)), strict=True):
        if base[1] > 245 and red[1] < 12:
            waiting += wiped == base and 90 < onset[1] < 190
            feathered += 30 < wiped[1] < 220 and red[1] < onset[1] < wiped[1]
    assert waiting > 50
    assert feathered > 10


def test_feathered_wipe_blends_alpha_for_body_readings_and_outline(tmp_path: Path):
    line = LyricSource("lead", 0.5, 1.5, "H", (
        LyricUnit(0, 1, (LyricSegment(0.5, 1.5, "H"),)),
    ))
    clear = Color.hex("#FF000000")
    white = Color.hex("#FFFFFF")
    track = Track(
        source=(line,), font="DejaVu Sans", size=86, ruby_size=48, rows=1,
        anchor="center", color=clear, ruby_color=white, outline_color=white,
        ruby_outline_color=clear, border=4, ruby_border=0,
        highlight=WipeHighlight(white, ruby_color=clear, outline_color=clear,
                                feather=24, ruby_feather=24),
        transitions=TransitionPreset(enter="none", exit="none"), tail=1,
    )
    scene = Scene(width=W, height=H, fps=12).add(track)
    span = scene.measure(track, {"line": LyricSpan("lead")})["line"]
    [body], [ruby] = span.body, span.ruby
    assert body.ink is not None and ruby.ink is not None
    frames = _render_frames(scene.export(tmp_path / "rgba-wipe.hook"), range(23), fps=12)

    def sample(frame: bytes, x: float, y: float) -> tuple[int, ...]:
        offset = (round(y) * W + round(x)) * 3
        return tuple(frame[offset:offset + 3])

    # The crossbars span the transition. The red RGB of the transparent
    # endpoint must not leak into either gray result.
    for glyph, bright_at_end in ((body, True), (ruby, False)):
        box = glyph.ink
        assert box is not None
        x, y = box.x + box.width / 2, box.y + box.height / 2
        brightness = [sample(frame, x, y) for frame in frames.values()]
        solid = brightness[-1 if bright_at_end else 2]
        clear_pixel = brightness[2 if bright_at_end else -1]
        assert min(solid) > 245 and max(clear_pixel) < 36
        feather = [pixel for pixel in brightness[6:20] if 55 < pixel[1] < 225]
        assert len(feather) >= 2
        assert all(abs(red - green) < 20 for red, green, _ in feather)

    # A translucent outline must also fade into the sung state.
    box = body.ink
    outline = [sample(frame, box.x + 3, box.y + box.height + 2) for frame in frames.values()]
    assert min(outline[2]) > 200 and max(outline[-1]) < 36
    assert any(55 < green < 225 for _, green, _ in outline[6:20])


def test_gradient_stops_and_custom_material_respect_composite_opacity(tmp_path: Path):
    shape = VectorPath.rectangle(160, 80)
    gradient = DrawGradient(
        fill=((-60, Color.hex("#FF000000")), (60, Color.hex("#FFFFFF"))),
        axis="horizontal",
    )
    shade = ShaderPaint(
        "opaque",
        "fn shade(v:vec4<f32>, c:KaraPaintContext)->vec4<f32>{return vec4<f32>(1.);}",
    )
    ramp = PathDraw(shape, 0, 2, position=Vec2(160, 180), gradient=gradient)
    painted = PathDraw(shape, 0, 2, position=Vec2(470, 180),
                       materials=(MaterialClip("opaque"),))
    scene = Scene(width=W, height=H).add(ramp, Group((painted,), opacity=.5))
    scene.register_material(shade)
    frame = _render_frame(scene.export(tmp_path / "rgba-paint.hook"))

    def pixel(x: int) -> tuple[int, ...]:
        i = (180 * W + x) * 3
        return tuple(frame[i:i + 3])

    assert max(pixel(90)) < 36
    assert min(pixel(230)) > 245
    mid = pixel(160)
    assert 110 < min(mid) <= max(mid) < 160
    assert 110 < min(pixel(470)) <= max(pixel(470)) < 160


def test_wipe_material_preserves_white_scanline_overlay(tmp_path: Path):
    from kara_templater import LyricEffect, LyricSpan

    gold = Color.hex("#d6a636")
    line = LyricSource("lead", 0.5, 2.5, "HH", (
        LyricUnit(0, 1, (LyricSegment(0.5, 1.5),)),
        LyricUnit(1, 2, (LyricSegment(1.5, 2.5),)),
    ))
    highlight = WipeHighlight(
        gold, feather=12, scanline=Scanline(Color.hex("#ffffff"), width=14, strength=0.95),
    )
    tint = ShaderPaint(
        "gold",
        "fn shade(v:vec4<f32>, c:KaraPaintContext)->vec4<f32>{return vec4<f32>(0.84,0.65,0.21,v.a);}",
    )

    def render(name, wipe_mix):
        effect = LyricEffect(LyricSpan("lead"), material=MaterialClip("gold", wipe_mix=wipe_mix))
        track = Track(
            source=(line,), font="DejaVu Sans", size=88, rows=1, border=0,
            color=gold, highlight=highlight, effects=(effect,),
            transitions=TransitionPreset(enter="none", exit="none"),
        )
        scene = Scene(width=W, height=H, fps=12).add(track)
        scene.register_material(tint)
        return _render_frames(scene.export(tmp_path / f"{name}.hook"), range(7, 21), fps=12)

    full = render("full", None)
    swept = render("swept", 0.49)
    assert any(
        blue > 120 and painted + 50 < blue
        for a, b in zip(swept.values(), full.values(), strict=True)
        for blue, painted in zip(a[2::3], b[2::3], strict=True)
    )


def test_phrase_ruby_uses_its_segment_clock_and_compiles_the_same_in_a_window(
    tmp_path: Path,
):
    from kara_templater import LyricEffect, LyricSpan

    line = LyricSource(
        "call",
        0.5,
        2,
        "AB",
        (LyricUnit(0, 2, (LyricSegment(0.5, 1, "x"), LyricSegment(1, 2, "y"))),),
    )
    track = Track(source=(line,), size=52, ruby_size=36, rows=1, font="DejaVu Sans")
    effect = LyricEffect(
        LyricSpan.text("call", "AB"), material=MaterialClip("pink"), target="ruby"
    )
    shader = ShaderPaint(
        "pink",
        """fn shade(ink: vec4<f32>, ctx: KaraPaintContext) -> vec4<f32> {
        return vec4<f32>(1.0, 0.1 * ctx.progress, 0.6, ink.a);
    }""",
    )

    def render(clock, start=0.0):
        scene = Scene(width=W, height=H, fps=8).add(
            replace(track, effects=(replace(effect, clock=clock),))
        )
        scene.register_material(shader)
        hook = tmp_path / f"{clock}-{start}.hook"
        with scene.prepare() as prepared:
            hook.write_bytes(prepared.export_hook(start=start, end=2))
        return _render_frames(hook, (0, 2) if start else (6, 8), fps=8)

    units = render("syllable")
    span = render("span")
    # During x the span clock also paints y, which has yet to start singing.
    assert _diff_pixels(units[6], span[6]) > 50
    # Reopening a window mid-note preserves the effect's original time and paint.
    window = render("syllable", 0.75)
    assert window[0] == units[6]
    assert window[2] == units[8]


@pytest.mark.parametrize("scale_x", [100, 140])
def test_temporary_replacement_moves_only_the_suffix_and_restores_its_clock(
    tmp_path: Path, scale_x: int,
):
    from kara_templater import LyricEffect, LyricReplacement, LyricSpan

    line = LyricSource(
        "row",
        0.1,
        1.6,
        "ABI!",
        tuple(
            LyricUnit(i, i + 1, (LyricSegment(0.1 + i * 0.35, 0.45 + i * 0.35),))
            for i in range(4)
        ),
    )
    word = LyricSpan.text("row", "B")
    suffix = LyricSpan.text("row", "I!")
    track = Track(
        (line,),
        font="DejaVu Sans",
        size=48,
        rows=1,
        tail=1,
        highlight=WipeHighlight(Color(255, 255, 255)),
        effects=(LyricEffect(suffix, sung_fill=Color(255, 0, 0)),),
        transitions=TransitionPreset(enter="none", exit="none"),
    )

    def render(label, indices, *edits):
        scene = Scene(width=W, height=H, end=2.4, fps=10)
        scene.add(replace(track, replacements=edits))
        path = tmp_path / (label + ".hook")
        portable = cast(dict[str, Any], scene.to_portable())
        portable["draws"][0]["track"]["layout"]["scaleX"] = scale_x
        path.write_bytes(compile_hook(portable))
        return _render_frames(path, indices, fps=10)

    def red_bounds(frame):
        xs = [
            p % W
            for p in range(W * H)
            if frame[3 * p] > 150 and max(frame[3 * p + 1 : 3 * p + 3]) < 75
        ]
        return (min(xs), max(xs))

    checkpoints = (8, 15, 17, 21)
    original = render("original", (*checkpoints, 14))
    for word_text, direction in (("WWW", 1), ("i", -1)):
        edit = LyricReplacement(
            word, word_text, at="release", offset=0.55, duration=0.62
        )
        slot = render("slot-" + word_text, checkpoints, edit)
        reflow = render("reflow-" + word_text, (*checkpoints, 18), replace(edit, layout="reflow"))
        for frame in (8, 21):
            assert original[frame] == slot[frame] == reflow[frame]
        for frame in (15, 17):
            assert _diff_pixels(original[frame], slot[frame]) > 50
            before = red_bounds(original[frame])
            assert red_bounds(slot[frame]) == before
            after = red_bounds(reflow[frame])
            assert all(
                (b - a) * direction > 5 for a, b in zip(before, after, strict=True)
            )
        if direction > 0:
            moving = render(
                "smooth-reflow", (8, 14, 16, 18, 21),
                replace(edit, layout="reflow", reflow_duration=.35),
            )
            assert moving[8] == original[8]
            assert moving[21] == original[21]
            before = red_bounds(original[14])[0]
            first = red_bounds(moving[14])[0]
            halfway = red_bounds(moving[16])[0]
            settled = red_bounds(reflow[18])[0]
            assert before < first < halfway < settled
            assert red_bounds(moving[18]) == red_bounds(reflow[18])


def test_lyric_anchor_follows_bound_motion_or_detaches_at_birth(tmp_path: Path):
    from kara_templater import LyricAnchor, LyricEffect, LyricSpan

    source = LyricSource(
        "row", 0.5, 1.5, "A", (LyricUnit(0, 1, (LyricSegment(0.5, 1.5),)),)
    )
    span = LyricSpan.text("row", "A")
    track = Track(
        (source,),
        font="DejaVu Sans",
        size=50,
        rows=1,
        tail=1,
        transitions=TransitionPreset(enter="none", exit="none"),
        effects=(LyricEffect(span, motion=Motion((Keyframe(0), Keyframe(1, x=80)))),),
    )

    def positions(detach):
        dot = PathDraw(
            VectorPath.rectangle(7, 7),
            0.5,
            2,
            position=Vec2(0, -40),
            brush=Brush(Color(255, 0, 0)),
        )
        group = Group((dot,), anchor=LyricAnchor(span, detach_at=detach))
        scene = Scene(width=W, height=H, end=2, fps=10).add(group, track)
        path = tmp_path / ("follow.hook" if detach is None else "detach.hook")
        scene.export(path)
        frames = _render_frames(path, (10, 15), fps=10)

        def center(frame):
            xs = [
                i % W
                for i in range(W * H)
                if frame[3 * i] > 180 and frame[3 * i + 1] < 60
            ]
            return (min(xs) + max(xs)) / 2

        return [center(frames[i]) for i in (10, 15)]

    follow, frozen = positions(None), positions(1.0)
    assert abs(follow[0] - frozen[0]) < 2
    assert follow[1] - follow[0] > 30
    assert frozen[1] == frozen[0]


def test_named_lyric_anchor_survives_sibling_reordering(tmp_path: Path):
    from kara_templater import LyricAnchor, LyricSpan

    source = Document(
        width=W, height=H,
        lyric_sources=(LyricSource("verse", 0.5, 1.5, "A", (LyricUnit(0, 1, (LyricSegment(0.5, 1.5),)),)),),
    )
    main = Track(
        source, id="main", font="DejaVu Sans", size=50, rows=1, anchor="center",
        region=Rect(0, 0, 200, 150), transitions=TransitionPreset(enter="none", exit="none"),
    )
    echo = replace(main, id="echo", region=Rect(340, 0, 200, 150))
    span = LyricSpan("verse")
    dot = PathDraw(VectorPath.rectangle(7, 7), 0.5, 1.5, position=Vec2(0, -40), brush=Brush(Color(255, 0, 0)))
    marker = Group((dot,), anchor=LyricAnchor(span, track="echo"))

    frames = []
    for index, tracks in enumerate(((main, echo), (echo, main))):
        scene = Scene(width=W, height=H, end=2, fps=10).add(Group((marker, *tracks)))
        hook = scene.export(tmp_path / f"named-anchor-{index}.hook")
        frame = _render_frame(hook, 10, fps=10)
        xs = [i % W for i in range(W * H) if frame[3 * i] > 180 and frame[3 * i + 1] < 60]
        assert len(xs) > 10
        glyph_x = scene.measure("echo", {"target": span})["target"].body[0].bounds.center.x
        assert (min(xs) + max(xs)) / 2 == pytest.approx(glyph_x, abs=4)
        frames.append(frame)
    assert frames[0] == frames[1]

    ambiguous = replace(marker, anchor=LyricAnchor(span))
    with pytest.raises(ValueError, match="ambiguous lyric anchor"):
        Scene(width=W, height=H).add(ambiguous, echo, main).compile_hook()


@pytest.mark.parametrize("moving", (False, True), ids=("fixed", "moving"))
def test_render_cross_group_handoffs_follow_fixed_or_authored_placement(tmp_path: Path, moving: bool):
    def syllable(id: str, start: float, end: float) -> LyricSource:
        return LyricSource(id, start, end, "A", (LyricUnit(0, 1, (LyricSegment(start, end),)),))

    outgoing = Track(
        (syllable("out", 1, 2),),
        rows=1, font="DejaVu Sans", color=Color(255, 0, 0), preview=0, tail=1, lane_gap=0,
        region=Rect(200, 120, 200, 150), transitions=TransitionPreset(enter="none", exit="none"),
    )
    incoming = replace(
        outgoing, source=(syllable("in", 2.6, 3.6),), preview=1.2, color=Color(0, 255, 0),
        region=Rect(300, 120, 200, 150),
    )
    motion = Motion((Keyframe(0), Keyframe(1, y=-90))) if moving else None
    nested = Group((incoming,), position=Vec2(-100, 0))
    scene = Scene(width=W, height=H, fps=10, end=4).add(Group((outgoing,)), Group((nested,), motion=motion))
    frames = _render_frames(scene.export(tmp_path / "group-handoff.hook"), (25, 28), fps=10)

    def colors(frame: bytes) -> tuple[int, int]:
        pixels = zip(frame[::3], frame[1::3], frame[2::3], strict=True)
        red = green = 0
        for r, g, b in pixels:
            red += r > 150 and g < 90 and b < 90
            green += g > 150 and r < 90 and b < 90
        return red, green

    red, green = colors(frames[25])
    assert red > 100
    assert green > 100 if moving else green == 0
    red, green = colors(frames[28])
    assert green > 100
    assert red > 100 if moving else red == 0


def test_scheduled_dissolve_keeps_shared_reading_until_last_cell(tmp_path: Path):
    from kara_templater import GlyphBinding

    line = LyricSource("pair", 0.1, 1.5, "HH", (
        LyricUnit(0, 2, (LyricSegment(0.1, 1.5, "XX"),)),
    ))
    dust = StippleDissolve(colors=(Color(255, 0, 0),), lifetime=0.5)
    track = Track(
        (line,), rows=1, font="DejaVu Sans", size=90, anchor="center",
        color=Color(255, 255, 255), ruby_color=Color(0, 255, 0),
        preview=0, tail=0.4, transitions=TransitionPreset(enter="none", exit="none"),
        bindings=(GlyphBinding(LyricSpan(), lambda ctx: dust.at(.4 + .5 * ctx.index, duration=.15)),),
    )
    hook = tmp_path / "shared-reading.hook"
    Scene(width=W, height=H, fps=24, end=1.9).add(track).export(hook)
    frames = _render_frames(hook, (7, 16, 29))

    def counts(index: int):
        frame = frames[index]
        white = green = red = 0
        for r, g, b in zip(frame[::3], frame[1::3], frame[2::3], strict=True):
            white += min(r, g, b) > 180
            green += g > max(r, b) + 60
            red += r > max(g, b) + 60
        return white, green, red

    body, ruby, dust_before = counts(7)
    partial, reading, dust_during = counts(16)
    remaining, remaining_ruby, _ = counts(29)
    assert min(body, ruby) > 100 and dust_before == 0
    assert body * .35 < partial < body * .65
    assert reading > ruby * .9 and dust_during > 20
    assert remaining == remaining_ruby == 0


def test_bound_exits_survive_handoff_and_dust_uses_pose_at_release(tmp_path: Path):
    from kara_templater import GlyphBinding

    def line(name, text, start, end):
        unit = LyricUnit(0, len(text), (LyricSegment(start, end),))
        return LyricSource(name, start, end, text, (unit,))

    dust = StippleDissolve(
        colors=(Color(255, 0, 0),), lifetime=0.5, spread=0, drift=Vec2(0, 0),
    )

    def leave(ctx):
        if ctx.index == 0:
            return Motion((Keyframe(0), Keyframe(0.4, opacity=0))).at(0.9)
        slide = Motion((Keyframe(0), Keyframe(0.5, x=160)))
        return slide.at(0.6), dust.at(1.0, duration=0.3)

    track = Track(
        (line("first", "HH", 0.2, 0.7), line("second", "I", 0.8, 1.55)),
        font="DejaVu Sans", rows=1, anchor="center", size=80, preview=0, tail=0,
        lane_gap=0, transitions=TransitionPreset(enter="none", exit="none"),
        bindings=(GlyphBinding(LyricSpan("first"), leave),),
    )
    scene = Scene(width=W, height=H, fps=20, end=1.8).add(track)
    assert [row.display for row in scene.layout().tracks[0].lines] == [(0.2, 0.7), (0.8, 1.55)]
    hook = tmp_path / "overlap.hook"
    scene.export(hook)
    frames = _render_frames(hook, (17, 20, 25, 28), fps=20)

    def columns(frame, dust=False):
        pixels = zip(frame[::3], frame[1::3], frame[2::3], strict=True)
        return [i % W for i, (r, g, b) in enumerate(pixels)
                if (r > max(g, b) + 60 if dust else min(r, g, b) > 140)]

    overlap = columns(frames[17])
    assert min(overlap) < 280 and max(overlap) > 440
    assert any(317 <= x <= 323 for x in overlap)
    released = [x for x in columns(frames[20]) if x > 400]
    particles = columns(frames[25], dust=True)
    assert len(particles) > 50
    assert abs(sum(particles) / len(particles) - sum(released) / len(released)) < 6
    assert all(310 < x < 330 for x in columns(frames[28]))


@pytest.mark.parametrize("kind", ["unwrite", "fade"])
def test_post_sweep_uses_last_reverse_crossing_and_shared_ruby(tmp_path: Path, kind):
    line = LyricSource("pair", .1, 2., "HH", (
        LyricUnit(0, 2, (LyricSegment(.1, .6, "XX"), LyricSegment(1., 2., "XX")), repeat=True),
    ))
    track = Track(
        (line,), font="DejaVu Sans", rows=1, size=86, ruby_size=30,
        anchor="center", preview=0, tail=.6, border=0, ruby_border=0,
        highlight=WipeHighlight(Color(255, 255, 255), reverse=True, pacing="notes"),
        transitions=TransitionPreset(
            enter="none", exit=kind, exit_duration=.25, exit_timing=PostSweep(delay=.08),
        ),
    )
    scene = Scene(width=W, height=H, fps=24, end=2.6).add(track)
    cells = scene.measure(track, {"pair": LyricSpan()}, sweep="fill")["pair"]
    assert len(cells.body[1].sweeps) == 2
    assert cells.body[1].sweeps[-1].complete == pytest.approx(1.5, abs=.02)
    hook = tmp_path / "post.hook"
    scene.export(hook)
    frames = _render_frames(hook, (20, 37, 46, 58))

    def visible(index):
        result = []
        for cell in (*cells.body, *cells.ruby):
            assert cell.ink
            x, y, w, h = cell.ink.to_list()
            result.append(any(
                frames[index][3 * (yy * W + xx)] > 80
                for yy in range(round(y), round(y + h))
                for xx in range(round(x), round(x + w))
            ))
        return result

    assert cells.ruby
    assert all(visible(20))  # Rest between two sweeps
    assert all(visible(37))  # Inside the delay
    assert visible(46) == [True, False] + [True] * len(cells.ruby)
    assert not any(visible(58))


def test_post_sweep_lag_skips_spaces_and_staggers_tail(tmp_path: Path):
    line = LyricSource("test", .2, 1.7, "H HHH", (
        LyricUnit(0, 2, (LyricSegment(.2, .4),)),
        LyricUnit(2, 3, (LyricSegment(.4, .7),)),
        LyricUnit(3, 4, (LyricSegment(.7, 1.2),)),
        LyricUnit(4, 5, (LyricSegment(1.2, 1.7),)),
    ))
    track = Track(
        (line,), font="DejaVu Sans", rows=1, size=80, anchor="center", tail=0,
        highlight=WipeHighlight(Color(255, 255, 255)), border=0,
        transitions=TransitionPreset(
            enter="none", exit="fade", exit_duration=.15,
            exit_timing=PostSweep(lag=2, at="enter", delay=.05, tail_step=.3),
        ),
    )
    scene = Scene(width=W, height=H, fps=24, end=2.4).add(track)
    cells = scene.measure(track, {"line": LyricSpan()})["line"].body
    hook = tmp_path / "lag.hook"
    scene.export(hook)
    starts = (.75, 1.25, 1.75, 2.05)
    indices = (round((start + delta) * 24) for start in starts for delta in (-.04, .2))
    frames = _render_frames(hook, indices)
    # Check each glyph's centre stroke before and after its own fade.
    points = [cell.ink.center for cell in cells if cell.ink]
    assert len(points) == 4
    for point, start in zip(points, starts, strict=True):
        offset = 3 * (round(point.y) * W + round(point.x))
        assert frames[round((start - .04) * 24)][offset] > 180
        assert frames[round((start + .2) * 24)][offset] < 40


def test_uniform_blur_matches_full_pyramid(tmp_path: Path):
    from kara_templater import VariableBlur

    def render(full: bool):
        scene = Scene(width=W, height=H, fps=24)
        for x, keys in (
            (120, ((0.0, 4.0),)),
            (320, ((0.0, 7.0),)),
            (520, ((0.0, 2.0), (0.25, 3.75), (0.5, 2.5))),
        ):
            # Later keys force all levels to be packed without affecting these frames.
            if full:
                keys = (*keys, (1.0, keys[-1][1]), (1.25, 0.0), (1.5, 8.0))
            blur = VariableBlur(keys, max_blur=8, axis="uniform")
            scene.add(PathDraw(
                VectorPath.rectangle(24, 120), 0, 2, Vec2(x, 180),
                brush=Brush(blur=1, variable_blur=blur),
            ))
        return _render_frames(scene.export(tmp_path / f"uniform-{full}.hook"), (0, 3, 6, 12))

    sparse, reference = render(False), render(True)
    assert sparse[0] != sparse[6]
    for frame, pixels in sparse.items():
        # Atlas placement can change rounding of normalized texture coordinates.
        assert max(abs(a - b) for a, b in zip(pixels, reference[frame], strict=True)) <= 1


def test_repacking_masks_preserves_earlier_blur_frames(tmp_path: Path):
    from kara_templater import VariableBlur

    blur = VariableBlur(((0, 0), (0.5, 8)), max_blur=8, axis="uniform")
    scene = Scene(width=W, height=H, fps=24).add(
        PathDraw(VectorPath.rectangle(1700, 12), 0, 1, Vec2(320, 45)),
        PathDraw(VectorPath.rectangle(430, 120), 0, 1, Vec2(320, 180), brush=Brush(variable_blur=blur)),
    )
    frames = (0, 2, 5, 9, 12)
    narrow = _render_frames(scene.export(tmp_path / "narrow.hook"), frames)
    # The last mask forces a wider atlas after all earlier UVs were recorded.
    scene.add(PathDraw(VectorPath.rectangle(2400, 30), 1, 2, Vec2(320, 180)))
    wide = _render_frames(scene.export(tmp_path / "wide.hook"), frames)
    assert narrow[0] != narrow[12]
    for frame in frames:
        assert max(abs(a - b) for a, b in zip(narrow[frame], wide[frame], strict=True)) <= 1


def test_variable_blur_resolves_one_mask_top_to_bottom(tmp_path: Path):
    from kara_templater import VariableBlur

    focus = VariableBlur(((0, 0), (0.5, 90)), max_blur=12)
    bar = PathDraw(
        VectorPath.rectangle(24, 120), 0.25, 1.5, Vec2(320, 180),
        brush=Brush(variable_blur=focus),
    )
    scene = Scene(width=W, height=H, fps=24).add(bar)
    scene.export(tmp_path / "focus.hook")
    frames = _render_frames(tmp_path / "focus.hook", (0, 6, 12, 19))

    def red(frame: int, x: int, y: int) -> int:
        return frames[frame][3 * (W * y + x)]

    assert red(0, 320, 140) < 30
    # One vertical edge, sampled just inside and outside the original bounds.
    assert red(6, 310, 140) > 240 and red(6, 304, 140) < 30
    assert 100 < red(6, 310, 220) < 210 and red(6, 304, 220) > 60
    assert red(6, 310, 220) < red(12, 310, 220) <= red(19, 310, 220)
    assert red(19, 304, 220) < 30 and red(19, 310, 220) > 240


def test_keyframe_skew_and_stroke_interpolate_on_one_shape(tmp_path: Path):
    scene = Scene(width=W, height=H, fps=24)
    motion = Motion((
        Keyframe(0, skew_x=-0.5, border=0, fill=Color(255, 0, 0), outline=Color(255, 255, 0)),
        Keyframe(0.5, border=6, fill=Color(0, 0, 255), outline=Color(0, 255, 0)),
    ))
    scene.add(PathDraw(
        VectorPath.rectangle(20, 80), 0, 1, position=Vec2(320, 180),
        brush=Brush(Color(255, 255, 255)), motion=motion,
    ))
    hook = tmp_path / "stroke.hook"
    scene.export(hook)
    frames = _render_frames(hook, (0, 6, 13))

    def pixel(frame: int, x: int, y: int = 180):
        offset = 3 * (W * y + x)
        return tuple(frames[frame][offset:offset + 3])

    assert pixel(0, 335, 150) == (255, 0, 0)
    assert pixel(0, 320, 150) == pixel(0, 337)
    assert pixel(0, 331) == pixel(0, 337)
    assert pixel(6, 320) == pytest.approx((128, 0, 128), abs=1)
    assert pixel(6, 331) == pytest.approx((128, 255, 0), abs=1)
    assert pixel(6, 333) == pixel(0, 337)
    assert pixel(13, 320, 150) == (0, 0, 255)
    assert pixel(13, 333) == (0, 255, 0)
    assert pixel(13, 337) == pixel(0, 337)


def test_oblique_and_polyline_focus_use_local_coordinates(tmp_path: Path):
    from kara_templater import VariableBlur

    scene = Scene(width=W, height=H, fps=24)
    for x, mask in (
        (160, VariableBlur(((0, 0),), 12, 6, axis="angle", angle=45)),
        (
            480,
            VariableBlur(
                ((0, 10),),
                12,
                6,
                axis="path",
                path=(Vec2(-25, -40), Vec2(30, -40), Vec2(30, 45)),
            ),
        ),
    ):
        scene.add(
            PathDraw(
                VectorPath.rectangle(24, 120),
                0,
                1,
                Vec2(x, 180),
                brush=Brush(variable_blur=mask),
            )
        )
    hook = tmp_path / "geometry.hook"
    scene.export(hook)
    frame = _render_frames(hook, (0,))[0]
    for x in (150, 470):
        assert frame[3 * (140 * W + x)] > 240
        assert 100 < frame[3 * (220 * W + x)] < 210
