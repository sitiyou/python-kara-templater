"""Build gallery and component examples with the original documentation-site lettering."""

import argparse
from dataclasses import replace
from math import cos, hypot, pi, sin
from pathlib import Path
from typing import Any, Literal, cast

from kara_templater import (
    Brush,
    Color,
    DrawGradient,
    Extrusion,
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
    Rect,
    Scanline,
    Scene,
    SecondaryOutline,
    ShaderMotion,
    ShaderPaint,
    SwitchHighlight,
    TextDraw,
    Track,
    Transform,
    TransitionKind,
    TransitionPreset,
    Vec2,
    VectorPath,
    WipeHighlight,
)

WIDTH, HEIGHT = 640, 240
GOLD = Color.hex("#ffcf83")
CYAN = Color.hex("#78dbea")
PINK = Color.hex("#ed92ba")
WHITE = Color.hex("#fbf6eb")
GRADIENT = Gradient(((0, CYAN), (1, PINK)))


def sample_line(
    *parts: tuple[str, float], start: float = 1.2, cue: str = "", line_id: str = "line"
) -> LyricSource:
    """Each part gives the text (optionally body|reading) and its sung duration."""
    text = ""
    units = []
    at = start
    for part, duration in parts:
        body, _, reading = part.partition("|")
        stop = at + duration
        segment = LyricSegment(at, stop, reading or None)
        units.append(LyricUnit(len(text), len(text) + len(body), (segment,)))
        text += body
        at = stop
    cues = (LyricCue("count", cue, placement="inline"),) if cue else ()
    return LyricSource(line_id, start, at, text, tuple(units), cues=cues)


def ribbon_scene(text: str = "揺らめく旋律", font: str = "Noto Sans CJK JP") -> Scene:
    """Move an adjustable band across the sample lettering."""
    scene = Scene(width=WIDTH, height=HEIGHT, end=4)
    scene.register_material(
        ShaderPaint(
            "band",
            """
fn shade(ink: vec4<f32>, ctx: KaraPaintContext, tint: vec3<f32>, width: f32,
         softness: f32, strength: f32) -> vec4<f32> {
    let front = mix(0.25, 0.75, clamp((ctx.time - 0.8) / 2.4, 0.0, 1.0)) * 640.0;
    let distance = abs(ctx.screen.x - front);
    let band = 1.0 - smoothstep(max(0.0, width * 0.5 - softness), width * 0.5, distance);
    return vec4<f32>(mix(ink.rgb, tint, band * strength), ink.a);
}
""",
        )
    )
    scene.add(
        TextDraw(
            text,
            0,
            4,
            font=font,
            size=40,
            position=Vec2(WIDTH / 2, HEIGHT / 2),
            materials=(
                MaterialClip(
                    "band",
                    arguments=(
                        PaintInput("scanline_color", PINK),
                        PaintInput("scanline_width", 40.0),
                        PaintInput("scanline_softness", 8.0),
                        PaintInput("scanline_strength", 1.0),
                    ),
                ),
            ),
        )
    )
    return scene


def morph_scene() -> Scene:
    """Morph paired outlines over 0.35 seconds and hold each endpoint."""
    scene = Scene(width=WIDTH, height=HEIGHT, end=4, fps=60)
    start, end = 2 - 0.35 / 2, 2 + 0.35 / 2
    for i, (a, b) in enumerate(zip("光る夜空", "星の庭へ", strict=True)):
        source = VectorPath.from_text(a, "Noto Sans CJK JP", size=54)
        target = VectorPath.from_text(b, "Noto Sans CJK JP", size=54)
        p = Vec2(WIDTH / 2 + (i - 1.5) * 80, HEIGHT / 2)
        scene.add(
            PathDraw(source, 0, start, position=p),
            Transform(source, target, start, end, position=p, easing="smooth"),
            PathDraw(target, end, 4, position=p),
        )
    return scene


def sample_track(*lines: LyricSource, font: str = "Noto Sans CJK JP") -> Track:
    return Track(
        source=lines,
        anchor="center",
        region=Rect(0, 0, WIDTH, HEIGHT),
        rows=1,
        size=39,
        font=font,
        color=WHITE,
        preview=1.0,
        tail=0.65,
        highlight=WipeHighlight(color=CYAN),
    )


def scanline_and_glow() -> Scene:
    band = Scanline(color=GOLD, width=16, softness=5)
    track = replace(
        sample_track(
            sample_line(("夜空", 0.30), ("に", 0.25), ("響く", 0.40), ("光の中", 1.05))
        ),
        glow=Glow(PINK, border=3, blur=6),
        after_glow=Glow(CYAN, border=3, blur=6),
        highlight=WipeHighlight(color=CYAN, feather=8, scanline=band),
    )
    return Scene(width=WIDTH, height=HEIGHT, end=4).add(track)


def timed_ruby() -> Scene:
    track = replace(
        sample_track(sample_line(("星|ほし", 0.48), ("の", 0.20), ("声|こえ", 1.32))),
        highlight=WipeHighlight(color=CYAN, ruby_color=GOLD, reading_units=True),
    )
    return Scene(width=WIDTH, height=HEIGHT, end=4).add(track)


def onset_sparkles() -> Scene:
    track = replace(
        sample_track(
            sample_line(
                ("星", 0.15),
                ("の", 0.15),
                ("海", 0.28),
                ("を", 0.47),
                ("駆け抜けて", 0.95),
            )
        ),
        particles={"kind": "twinkle", "seed": 4},
    )
    return Scene(width=WIDTH, height=HEIGHT, end=4).add(track)


def pulse_and_slide() -> Scene:
    track = replace(
        sample_track(sample_line(("光", 0.2), ("る", 0.2), ("夜", 0.6), ("空", 1.0))),
        highlight=WipeHighlight(color=GOLD, pulse="utopia"),
        after_gradient=GRADIENT,
        transitions=TransitionPreset(exit="slide_out", exit_duration=0.55),
    )
    return Scene(width=WIDTH, height=HEIGHT, end=4).add(track)


def count_in() -> Scene:
    lead = replace(
        sample_track(sample_line(("光の中へ", 2.0), cue="signal")),
        region=Rect(0, 0, WIDTH, HEIGHT / 2),
        cues={"signal": {"type": "signal", "steps": 3, "step_duration_hint": 1 / 3}},
    )
    harmony = replace(
        sample_track(sample_line(("声を重ねて", 2.0))),
        region=Rect(0, HEIGHT / 2, WIDTH, HEIGHT / 2),
        size=28,
    )
    return Scene(width=WIDTH, height=HEIGHT, end=4).add(lead, harmony)


def cue_placement() -> Scene:
    line = sample_line(("夜空|よぞら", 0.40), ("に", 0.18), ("響|ひび", 0.32), ("く", 0.18), ("声|こえ", 0.92))
    scene = Scene(width=WIDTH, height=HEIGHT, start=0.22, end=1.44)
    # The inline example needs room for both the lamps and the lyric.
    for edge, left, width in ((None, 0, 300), ("above", 300, 170), ("below", 470, 170)):
        preset: dict[str, object] = {"type": "signal", "steps": 3, "step_duration_hint": 1 / 3}
        if edge:
            preset["lineEdge"] = edge
        if edge == "above":
            preset["direction"] = "right_to_left"
        marker = LyricCue("pickup", "lamps", placement="independent" if edge else "inline")
        track = sample_track(replace(line, cues=(marker,)))
        scene.add(replace(track, region=Rect(left, 0, width, HEIGHT),
                          size=22, cues={"lamps": preset}))
    return scene


def gradient_outline() -> Scene:
    track = replace(
        sample_track(
            sample_line(
                ("星|ほし", 0.36),
                ("の", 0.2),
                ("庭|にわ", 0.60),
                ("へ", 0.30),
                start=0.55,
            ),
            sample_line(
                ("光|ひかり", 0.55),
                ("を", 0.2),
                ("追|お", 0.40),
                ("う", 0.20),
                start=2.15,
                line_id="next",
            ),
        ),
        preview=0.2,
        tail=0.1,
        after_gradient=GRADIENT,
        secondary_outline=SecondaryOutline(2, PINK),
    )
    return Scene(width=WIDTH, height=HEIGHT, end=4).add(track)


def moving_gradient(text: str = "Sing in color") -> Scene:
    scene = Scene(width=WIDTH, height=HEIGHT, end=4)
    gradient = DrawGradient(fill=((0, CYAN), (60, PINK)))
    scene.register_motion(
        ShaderMotion(
            "bob",
            """
    fn offset(p: f32) -> vec2<f32> { return vec2<f32>(0.0, 10.0 * sin(p * 6.28318)); }
    """,
            arity=0,
        )
    )
    return scene.add(
        TextDraw(
            text,
            0,
            4,
            font="DejaVu Sans",
            size=52,
            gradient=gradient,
            position=Vec2(WIDTH / 2, HEIGHT / 2),
            motion=Motion.shader("bob"),
        )
    )


GALLERY = {
    "scanline-and-glow": scanline_and_glow,
    "ruby-sweep": timed_ruby,
    "sweep-particles": onset_sparkles,
    "pulse-and-drift": pulse_and_slide,
    "count-in": count_in,
    "wgsl-ribbon": ribbon_scene,
    "gradient-paint": moving_gradient,
    "gradient-outline-wipe": gradient_outline,
    "text-transform": morph_scene,
}


def word(text: str = "Sing") -> TextDraw:
    return TextDraw(
        text,
        0,
        4,
        font="DejaVu Sans",
        bold=True,
        size=60,
        position=Vec2(WIDTH / 2, HEIGHT / 2),
        brush=Brush(color=CYAN),
    )


def motion_study(effect: str) -> Scene:
    frame = Keyframe
    motions = {
        "transform": (
            frame(0),
            frame(1, rotation=25),
            frame(2),
            frame(3, rotation=-25),
            frame(4),
        ),
        "fade-in": (frame(0, opacity=0), frame(1.8)),
        "fade-out": (frame(1.5), frame(3.2, opacity=0)),
        "slide": (frame(0, x=-150, opacity=0, easing="smooth"), frame(1.9)),
        "shake": tuple(frame(i / 6, x=24 * sin(i * pi / 2)) for i in range(21)),
        "jump": (frame(0.5), frame(1.45, y=-56), frame(2.4)),
        "scale-pulse": (frame(0.5), frame(1.5, scale_x=1.45, scale_y=1.45), frame(2.5)),
        "curve-in": tuple(
            frame(
                i / 12,
                x=-140 * (1 - i / 24) ** 2,
                y=50 * (1 - i / 24) ** 2 - 160 * (1 - i / 24) * (i / 24),
            )
            for i in range(25)
        ),
        "drift-out": (
            frame(1),
            frame(3, x=110, y=-65, scale_x=0.65, scale_y=0.65, opacity=0),
        ),
        "tween": (
            frame(0),
            frame(1.25, x=24, scale_x=0.92, scale_y=0.92),
            frame(2, x=100, scale_x=0.65, scale_y=0.65),
        ),
        "timeline": (
            frame(0, opacity=0),
            frame(0.5),
            frame(1),
            frame(1.5, y=-48),
            frame(2),
            frame(3, opacity=0),
        ),
        "state-function": tuple(
            frame(i / 12, opacity=0.5 + 0.5 * cos(i * pi / 8)) for i in range(49)
        ),
    }
    keys = motions[effect]
    return Scene(
        width=WIDTH,
        height=HEIGHT,
        start=max(0, keys[0].time - 0.1),
        end=min(4, keys[-1].time + 0.15),
    ).add(replace(word(), motion=Motion(keys)))


def path_study(effect: str) -> Scene:
    scene = Scene(width=WIDTH, height=HEIGHT, end=3.3)
    center = Vec2(WIDTH / 2, HEIGHT / 2)
    if effect in {"morph-path", "path-function"}:
        points = (
            [(-85, 55), (0, -78), (85, 55), (0, 36)]
            if effect == "morph-path"
            else [(-85, 45), (0, -75), (85, 45)]
        )
        dest = (
            [(-85, 0), (0, -80), (85, 0), (0, 80)]
            if effect == "morph-path"
            else [(x, y + x / 2) for x, y in points]
        )
        scene.start, scene.end = 0.3, 2.65
        a, b = VectorPath.polygon(points), VectorPath.polygon(dest)
        return scene.add(
            PathDraw(a, 0, 0.4, position=center),
            Transform(a, b, 0.4, 2.5, position=center),
            PathDraw(b, 2.5, 4, position=center),
        )
    if effect == "write-path":
        scene.start, scene.end = 0.1, 2.15
        stem = VectorPath.rectangle(12, 110, centered=False)
        cross = VectorPath.rectangle(106, 12, centered=False)
        for shape, pos, axis, at in (
            (stem, Vec2(314, 65), "y", 0.2),
            (cross, Vec2(267, 65), "x", 1.2),
        ):
            name = "write_" + axis
            boundary = pos.y if axis == "y" else pos.x
            scene.register_material(
                ShaderPaint(
                    name,
                    f"""
fn shade(ink: vec4<f32>, ctx: KaraPaintContext) -> vec4<f32> {{
    let edge = {boundary:.1f} + 112.0 * clamp(ctx.time / 0.8, 0.0, 1.0);
    return vec4<f32>(ink.rgb, ink.a * (1.0 - smoothstep(edge, edge+1.0, ctx.screen.{axis})));
}}""",
                )
            )
            scene.add(
                PathDraw(shape, at, 4, position=pos, materials=(MaterialClip(name),))
            )
        return scene

    def point(t: float) -> Vec2:
        # Cubic Bezier shared by the leader, follower and visible trail.
        u = 1 - t
        return Vec2(
            -145 * u**3 - 171 * u * u * t + 36 * u * t * t + 145 * t**3,
            24 * u**3 - 330 * u * u * t + 285 * u * t * t - 28 * t**3,
        )

    if effect in {"move-along", "follow-object"}:
        scene.end = 2.8 if effect == "follow-object" else 2.55
        for delay, dy, radius, color in [(0.0, 0, 12, CYAN)] + (
            [(0.24, 25, 8, PINK)] if effect == "follow-object" else []
        ):
            keys = tuple(
                Keyframe(
                    delay + 2.4 * i / 32, x=point(i / 32).x, y=point(i / 32).y + dy
                )
                for i in range(33)
            )
            scene.add(
                PathDraw(
                    VectorPath.circle(radius),
                    delay,
                    4,
                    position=center,
                    brush=Brush(color=color),
                    motion=Motion(keys),
                )
            )
        return scene
    # Make a ribbon whose two edges follow the curve normal. The material
    # reveals a moving section in screen x (the curve is monotonic in x).
    points = [point(i / 64) for i in range(65)]
    upper, lower = [], []
    for i, p in enumerate(points):
        a, b = points[max(0, i - 1)], points[min(64, i + 1)]
        length = hypot(b.x - a.x, b.y - a.y)
        dx, dy = 3 * (a.y - b.y) / length, 3 * (b.x - a.x) / length
        upper.append(Vec2(p.x + dx, p.y + dy))
        lower.append(Vec2(p.x - dx, p.y - dy))
    scene.register_material(
        ShaderPaint(
            "trail",
            """
fn shade(ink: vec4<f32>, ctx: KaraPaintContext) -> vec4<f32> {
    let head = 175.0 + 380.0 * clamp(ctx.time / 3.2, 0.0, 1.0);
    let x = ctx.screen.x;
    return vec4<f32>(ink.rgb, ink.a * smoothstep(head-88.0,head-74.0,x) * (1.0-smoothstep(head-1.0,head,x)));
}""",
        )
    )
    return scene.add(
        PathDraw(
            VectorPath.polygon(upper + lower[::-1]),
            0,
            4,
            position=center,
            brush=Brush(color=PINK if effect == "ribbon" else CYAN),
            materials=(MaterialClip("trail"),),
        )
    )


def mask_study(effect: str) -> Scene:
    scene = Scene(
        width=WIDTH, height=HEIGHT, end=2.15 if effect == "vector-clip" else 2.55
    )
    masks = {
        "rectangle-clip": "1.0-smoothstep(0.0,1.0,x-(195.0+250.0*p))",
        "rectangle-function": "1.0-smoothstep(0.0,1.0,abs(x-320.0)-140.0*p)",
        "vector-clip": "1.0-smoothstep(82.0,84.0,length(ctx.screen-vec2<f32>(320.0,120.0)))",
    }
    scene.register_material(
        ShaderPaint(
            "mask",
            f"""
fn shade(ink: vec4<f32>, ctx: KaraPaintContext) -> vec4<f32> {{
    let p = clamp(ctx.time/2.4, 0.0, 1.0);
    let x = ctx.screen.x;
    return vec4<f32>(ink.rgb, ink.a * ({masks[effect]}));
}}""",
        )
    )
    slide = (
        Motion((Keyframe(0, x=-135), Keyframe(2))) if effect == "vector-clip" else None
    )
    return scene.add(
        replace(word("Reveal"), materials=(MaterialClip("mask"),), motion=slide)
    )


def band_study(effect: str) -> Scene:
    scene = Scene(width=WIDTH, height=HEIGHT, start=1.2, end=2.85)
    inks = {
        "sweep-brighten": "mix(base, vec3<f32>(1.0), 0.5)",
        "sweep-follow-before": "waiting",
        "sweep-follow-after": "sung",
        "sweep-gradient": "mix(waiting, sung, clamp((ctx.screen.y-80.0)/80.0,0.0,1.0))",
    }
    for x, paint in ((160, "vec3<f32>(0.59,0.95,1.0)"), (480, inks[effect])):
        name = f"strip_{x}"
        scene.register_material(
            ShaderPaint(
                name,
                f"""
fn shade(ink: vec4<f32>, ctx: KaraPaintContext) -> vec4<f32> {{
    let front = {x - 92:.1f} + 184.0 * clamp((ctx.time-1.0)/2.0, 0.0, 1.0);
    let waiting = vec3<f32>(0.44,0.35,0.66);
    let sung = vec3<f32>(0.86,0.52,0.17);
    let base = mix(sung,waiting,smoothstep(front-0.5,front+0.5,ctx.screen.x));
    let band = 1.0 - smoothstep(11.0,13.0,abs(ctx.screen.x-front));
    return vec4<f32>(mix(base,{paint},band),ink.a);
}}""",
            )
        )
        scene.add(
            replace(
                word("GLOW"),
                size=43,
                position=Vec2(x, 120),
                materials=(MaterialClip(name),),
            )
        )
    return scene


def draw_study(effect: str) -> Scene:
    scene = Scene(width=WIDTH, height=HEIGHT, end=4)
    label = word()
    if effect == "extrusion":
        return scene.add(
            replace(
                label, brush=Brush(color=CYAN, extrusion=Extrusion(Vec2(10, 14), PINK))
            )
        )
    if effect == "type-scale":
        return scene.add(
            replace(label, position=Vec2(160, 120)),
            replace(label, position=Vec2(480, 120), scale=Vec2(0.78, 1.32)),
        )
    if effect == "object-group":
        scene.end = 1.8
        ring = PathDraw(
            VectorPath.circle(88), 0, 1.8, brush=Brush(filled=False, border=3, outline_color=PINK)
        )
        pulse = Motion((
            Keyframe(0.05),
            Keyframe(0.85, scale_x=1.25, scale_y=1.25),
            Keyframe(0.90, scale_x=1.25, scale_y=1.25),
            Keyframe(1.70),
        ))
        return scene.add(
            Group((ring, replace(label, position=Vec2())), position=label.position, motion=pulse)
        )
    scene.start, scene.end = 0.3, 2.8
    for i in (3, 2, 1, 0):
        delay = i * 0.12
        scene.add(
            replace(
                label,
                start=delay,
                brush=Brush(color=PINK if i else CYAN, opacity=0.16 if i else 1),
                motion=Motion(
                    (
                        Keyframe(delay + 0.4),
                        Keyframe(delay + 1.35, y=-55),
                        Keyframe(delay + 2.3),
                    )
                ),
            )
        )
    return scene


def build(effect: str) -> Scene:
    if effect == "cue-placement":
        return cue_placement()
    if effect == "scatter-out":
        effect = "exit-scatter-out"
    if effect in {"glyph-transform", "path-draw"}:
        scene = morph_scene()
        # The PathDraw example holds the resolved outline on either side of the morph.
        scene.start, scene.end = (1.5, 2.6) if effect == "path-draw" else (1.7, 2.3)
        return scene
    if effect == "linear-gradient":
        return moving_gradient()
    if effect in GALLERY:
        return GALLERY[effect]()
    # Most lyric components demonstrate the sung passage from 1.2 to 3.2 seconds.
    scene = Scene(width=WIDTH, height=HEIGHT, start=1.1, end=3.35)
    if effect in {
        "transform",
        "fade-in",
        "fade-out",
        "slide",
        "shake",
        "jump",
        "scale-pulse",
        "curve-in",
        "drift-out",
        "tween",
        "timeline",
        "state-function",
    }:
        return motion_study(effect)
    if effect in {
        "move-along",
        "follow-object",
        "trail-path",
        "ribbon",
        "write-path",
        "morph-path",
        "path-function",
    }:
        return path_study(effect)
    if effect in {"rectangle-clip", "rectangle-function", "vector-clip"}:
        return mask_study(effect)
    if effect in {
        "sweep-brighten",
        "sweep-follow-before",
        "sweep-follow-after",
        "sweep-gradient",
    }:
        return band_study(effect)
    if effect in {"type-scale", "object-group", "echoes", "extrusion"}:
        return draw_study(effect)
    if effect == "material-effect":
        scene = ribbon_scene()
        scene.start, scene.end = 0.8, 3.2
        return scene
    if effect == "ruby":
        scene = timed_ruby()
        scene.start, scene.end = 1.1, 3.35
        return scene
    if effect == "shader-paint":
        scene = ribbon_scene("Sing", "DejaVu Sans")
        scene.start, scene.end = 1.4, 2.6
        return scene
    if effect == "shader-motion":
        return moving_gradient("Sing")
    cue = effect.removesuffix("-cue") if effect.endswith("-cue") else ""
    if effect == "sweep-ruby":
        base = sample_track(sample_line(("歌声|うたごえ", 2.0)))
    elif effect.startswith("sweep-"):
        base = sample_track(sample_line(("GLOW", 2.0)), font="DejaVu Sans")
    else:
        base = sample_track(
            sample_line(("S", 0.28), ("i", 0.34), ("n", 0.48), ("g", 0.9), cue=cue),
            font="DejaVu Sans",
        )
    track = base
    band = Scanline(color=GOLD, width=16, softness=5)
    if effect == "karaoke-rows":
        scene.start, scene.end = 0.5, 2.95
        lines = (
            sample_line(("Here ", 0.38), ("we", 0.65), start=0.6),
            sample_line(("go", 1.1), start=1.7, line_id="reply"),
        )
        return scene.add(
            replace(sample_track(*lines, font="DejaVu Sans"), rows=2, size=36)
        )
    if effect.startswith("cue-icon-"):
        icon = effect.removeprefix("cue-icon-")
        return scene.add(
            {
                "first": 0,
                "stop": 4,
                "transform": [1, 0, 0, 1, 270, 70],
                "path": {"icon": icon, "size": 100, "color": CYAN.to_u32()},
            }
        )
    if effect == "lyric-echo":
        scene.end = 3.5
        scene.add(replace(base, include_targets=True))
        tracks = cast(list[dict[str, Any]], scene.layout()["tracks"])
        row = tracks[0]["lines"][0]
        for target in row["targets"]["targets"]:
            if target["role"] == "syllable":
                slot = int(target["id"].rsplit(":", 1)[-1])
                a, b = target["timing"][0]
                px, py = target["position"]
                rx, ry = row["position"]
                scene.add(
                    TextDraw(
                        "Sing"[slot],
                        a,
                        b + 0.2,
                        font="DejaVu Sans",
                        size=base.size,
                        position=Vec2(rx + px, ry + py),
                        brush=Brush(color=PINK, opacity=0.58),
                        motion=Motion(
                            (Keyframe(a), Keyframe(b + 0.2, y=-30, opacity=0))
                        ),
                    )
                )
        return scene
    if effect == "lyric-highlights":
        line = next(iter(cast(tuple[LyricSource, ...], base.source)))
        for i, (unit, color) in enumerate(
            zip(line.units, (CYAN, PINK, GOLD, CYAN), strict=True)
        ):
            segment = unit.segments[0]
            cell = replace(
                sample_line(
                    (line.text[i], segment.end - segment.start), start=segment.start
                ),
                id=f"slot-{i}",
                start=line.start,
                end=line.end,
            )
            scene.add(
                replace(
                    base,
                    source=(cell,),
                    region=Rect(206 + i * 56, 0, 56, HEIGHT),
                    highlight=WipeHighlight(color=color),
                )
            )
        return scene
    if effect in {"stroke-flash", "vector-guide"}:
        if effect == "vector-guide":
            base = replace(base, source=(sample_line(("◆", 0.4), ("Sing", 1.6)),))
        entry = base.to_portable(width=WIDTH, height=HEIGHT)
        if effect == "stroke-flash":
            cast(dict[str, object], entry["output"])["strokeFlash"] = True
        else:
            triangle = VectorPath.polygon([(0.08, -0.72), (0.63, -0.38), (0.08, -0.04)])
            cast(dict[str, object], entry["layout"])["guideSymbols"] = {
                "◆": {"path": triangle.to_portable(), "advance": 0.72}
            }
        return scene.add({"track": entry})
    if effect in {"sweep-front-tint", "soft-front"}:
        base = sample_track(sample_line(("GLOW", 2.0)), font="DejaVu Sans")
        for x in (0, 320):
            track = replace(
                base,
                region=Rect(x, 0, 320, HEIGHT),
                size=31,
                highlight=WipeHighlight(
                    color=CYAN, feather=18 if x or effect == "sweep-front-tint" else 0
                ),
            )
            entry = track.to_portable(width=WIDTH, height=HEIGHT)
            if x:
                output = cast(dict[str, object], entry["output"])
                cast(dict[str, object], output["highlight"])["frontColor"] = (
                    GOLD.to_u32()
                )
            scene.add({"track": entry})
        return scene
    if cue or effect == "cue-wipe-stepped":
        scene.start, scene.end = 0.1, 1.33
    if effect == "cue-wipe-stepped":
        return scene.add(
            replace(
                base,
                source=(sample_line(("Sing", 2.0), cue="wipe"),),
                cues={
                    "wipe": {
                        "type": "wipe",
                        "progress": "stepped",
                        "steps": 3,
                        "step_duration_hint": 1 / 3,
                    }
                },
            )
        )
    if effect in {"sparkle", "petal"}:
        return scene.add(
            replace(
                base,
                particles={
                    "kind": "twinkle" if effect == "sparkle" else "petal",
                    "rate": 12,
                    "seed": 4,
                },
            )
        )
    if effect in {"default-recipe", "duotone", "karaoke-theme"}:
        return scene.add(
            replace(
                base,
                color=PINK if effect == "karaoke-theme" else WHITE,
                highlight=WipeHighlight(
                    color=CYAN,
                    pulse="utopia" if effect == "default-recipe" else None,
                    outline_color=GOLD if effect == "duotone" else None,
                ),
            )
        )
    if effect in {
        "highlight-scanline",
        "highlight-utopia-scanline",
        "highlight-zoom-pulse-scanline",
    }:
        mode = {
            "highlight-utopia-scanline": "utopia",
            "highlight-zoom-pulse-scanline": "zoom",
        }.get(effect)
        return scene.add(
            replace(
                base,
                highlight=WipeHighlight(
                    color=CYAN,
                    scanline=band,
                    pulse=cast(Literal["utopia", "zoom"] | None, mode),
                ),
            )
        )
    if effect.startswith(("entry-", "exit-")):
        side, name = effect.split("-", 1)
        if side == "entry":
            scene.start, scene.end = {
                "none": (0, 0.45),
                "glow-in": (0.1, 0.65),
                "fade": (0.1, 0.85),
                "note": (0.1, 1.5),
                "petal": (0.1, 1.5),
            }.get(name, (0.1, 1.15))
            if name in {"note", "petal"}:
                # Let the last particles settle without starting a colour wipe.
                base = replace(base, highlight=WipeHighlight(color=base.color))
        else:
            scene.start, scene.end = 3.15, 3.95
            if name == "glow-out":
                scene.end = 3.7
            elif name == "none":
                scene.start, scene.end = 3.6, 4
            elif name == "utopia":
                # Each character departs after its note. Keep the first departure in view.
                scene.start = 1.7
                base = replace(base, color=CYAN)
        if name in {
            "assemble-in",
            "dissolve-out",
            "sparkle",
            "ripple",
            "note",
            "petal",
            "snow",
            "snow-solid",
        }:
            entry = base.to_portable(width=WIDTH, height=HEIGHT)
            layout = cast(dict[str, object], entry["layout"])
            options = cast(dict[str, object], layout["track"])
            options["particles"] = {"kind": "none", "seed": 4}
            options["transitions"] = {
                side: name.replace("-", "_"),
                "entryDuration": 0.65,
                "exitDuration": 0.65,
            }
            return scene.add({"track": entry})
        kind = cast(TransitionKind, name.replace("-", "_"))
        track = replace(
            base,
            transitions=TransitionPreset(
                enter=kind if side == "entry" else "none",
                exit=kind if side == "exit" else "none",
                enter_duration=0.65,
                exit_duration=0.65,
            ),
        )
    elif cue:
        track = replace(base, cues={cue: {"type": cue, "steps": 3, "step_duration_hint": 1 / 3}})
    elif effect == "glow":
        track = replace(
            base,
            glow=Glow(PINK, border=3, blur=6),
            after_glow=Glow(CYAN, border=3, blur=6),
            highlight=WipeHighlight(color=CYAN, feather=8, scanline=band),
        )
    elif effect.startswith("decoration-"):
        kind = effect.removeprefix("decoration-").replace("-", "_")
        track = replace(base, particles={"kind": kind, "seed": 4})
    elif effect in {"highlight-utopia", "highlight-zoom-pulse"}:
        pulse = "zoom" if effect == "highlight-zoom-pulse" else "utopia"
        track = replace(base, highlight=WipeHighlight(color=GOLD, pulse=pulse))
    elif effect in {"secondary-outline", "lyric-gradient"}:
        track = replace(
            base,
            after_gradient=GRADIENT if effect != "secondary-outline" else None,
            secondary_outline=SecondaryOutline(2, PINK)
            if effect != "lyric-gradient"
            else None,
        )
    elif effect == "highlight-no-wipe":
        scene.end = 2.55  # The last syllable switches colour at its onset.
        track = replace(base, highlight=SwitchHighlight(color=CYAN))
    elif effect.startswith("sweep-"):
        wipe = WipeHighlight(color=CYAN)
        bands = {
            "color": replace(band, color=PINK),
            "width": replace(band, width=32),
            "softness": replace(band, softness=8),
            "strength": replace(band, strength=0.45),
        }
        name = effect.removeprefix("sweep-")
        if name in bands:
            wipe = replace(wipe, scanline=bands[name])
        elif name == "ruby":
            wipe = replace(
                wipe,
                ruby_color=GOLD,
                reading_units=True,
                scanline=replace(band, reading_only=True),
            )
        elif name == "feather":
            wipe = replace(wipe, feather=18)
        elif name == "angle":
            wipe = replace(wipe, angle=28)
        elif name == "reverse":
            wipe = replace(wipe, reverse=True)
        else:
            raise ValueError(effect)
        track = replace(base, highlight=wipe)
    elif effect.startswith("type-"):
        variants = {
            "family": replace(base, font="DejaVu Serif"),
            "size": replace(base, size=48),
            "bold": replace(base, bold=True),
            "italic": replace(base, italic=True),
            "spacing": replace(base, spacing=5),
            "border": replace(base, border=4),
            "blur": replace(base, blur=2),
            "shadow": replace(base, shadow=Vec2(4, 4)),
        }
        track = variants[effect.removeprefix("type-")]
    elif effect != "highlight-none":
        raise ValueError(effect)
    if effect.startswith(("type-", "sweep-")) and effect not in {
        "sweep-particles",
    }:
        scene.add(replace(base, size=25, region=Rect(0, 0, 320, 240)))
        track = replace(track, size=track.size * 25 / 39, region=Rect(320, 0, 320, 240))
    return scene.add(track)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("effect")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.effect).export(args.output)
