"""Build gallery and component examples with the original documentation-site lettering."""

import argparse
from dataclasses import replace
from math import cos, hypot, pi, radians, sin, tan
from pathlib import Path
from typing import Literal, cast

from kara_templater import (
    Animation,
    BarsCue,
    Brush,
    Color,
    Contour,
    ContourHighlight,
    CueIcon,
    Document,
    DrawGradient,
    Extrusion,
    FragmentClip,
    Glow,
    Gradient,
    Group,
    Icon,
    Keyframe,
    LyricCue,
    LyricEffect,
    LyricFragment,
    LyricReplacement,
    LyricSegment,
    LyricSource,
    LyricSpan,
    LyricSymbol,
    LyricUnit,
    LyricWipe,
    MaterialClip,
    Motion,
    PaintInput,
    ParticlePreset,
    PathDraw,
    PathMorph,
    PhaseMotion,
    PostSweep,
    Rect,
    ScalePulse,
    Scanline,
    Scene,
    SecondaryOutline,
    ShaderMotion,
    ShaderPaint,
    SignalCue,
    StippleDissolve,
    StippleMotif,
    StippleVignette,
    StippleWake,
    SweepBinding,
    SweepHit,
    SwitchHighlight,
    TextCue,
    TextDraw,
    Track,
    TransitionKind,
    TransitionPreset,
    VariableBlur,
    Vec2,
    VectorPath,
    VolumeCue,
    WipeCue,
    WipeHighlight,
    em,
    four_way_in,
    resolve_font,
)
from kara_templater.particles import ParticleKind

WIDTH, HEIGHT = 640, 240
GOLD = Color.hex("#ffcf83")
CYAN = Color.hex("#78dbea")
PINK = Color.hex("#ed92ba")
WHITE = Color.hex("#fbf6eb")
GRADIENT = Gradient(((0, CYAN), (1, PINK)))


def sample_line(
    *parts: tuple[str, float], start: float = 1.2, line_id: str = "line"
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
    return LyricSource(line_id, start, at, text, tuple(units))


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
            PathMorph(source, target, start, end, position=p, easing="smooth"),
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


def soft_shadow_comparison() -> Scene:
    """Place a blurred offset shadow layer behind sharp Japanese lettering."""
    line = sample_line(
        ("星|ほし", 0.45), ("の", 0.25), ("声|こえ", 0.65),
        ("が", 0.20), ("響|ひび", 0.45), ("く", 0.50),
    )
    lead = replace(
        sample_track(line),
        size=54,
        border=1.2,
        bold=True,
        outline_color=Color.hex("#314458"),
    )
    offset = Vec2(5, 8)
    shade = Color.hex("#000000a8")
    clear = Color.hex("#00000000")
    shadow_layer = replace(
        lead,
        layout_role="overlay",
        color=clear, ruby_color=clear,
        outline_color=clear, ruby_outline_color=clear,
        highlight=None,
        shadow=offset, shadow_color=shade, blur=8,
    )
    scene = Scene(width=WIDTH, height=HEIGHT, start=2.2, end=3.7)
    background = PathDraw(
        VectorPath.rectangle(WIDTH, HEIGHT), scene.start, 3.7,
        position=Vec2(WIDTH / 2, HEIGHT / 2),
        brush=Brush(Color.hex("#657d95")),
    )
    return scene.add(background, shadow_layer, lead)


def scanline_and_glow(document: Document | None = None) -> Scene:
    if document is None:
        scene = Scene(width=WIDTH, height=HEIGHT, end=4)
        base = sample_track(
            sample_line(("夜空", 0.30), ("に", 0.25), ("響く", 0.40), ("光の中", 1.05))
        )
    else:
        scene, base, _ = lettering_sample(document)
    px = base.size / 39  # The original preview uses a 39 px em.
    band = Scanline(color=GOLD, width=16 * px, softness=5 * px)
    track = replace(
        base,
        color=WHITE,
        glow=Glow(PINK, border=3 * px, blur=6 * px),
        after_glow=Glow(CYAN, border=3 * px, blur=6 * px),
        highlight=WipeHighlight(color=CYAN, feather=8 * px, scanline=band),
    )
    return scene.add(track)


def cue_placement() -> Scene:
    line = sample_line(("夜空|よぞら", 0.40), ("に", 0.18), ("響|ひび", 0.32), ("く", 0.18), ("声|こえ", 0.92))
    scene = Scene(width=WIDTH, height=HEIGHT, start=0.22, end=1.44)
    # The inline example needs room for both the lamps and the lyric.
    for edge, left, width in ((None, 0, 300), ("above", 300, 170), ("below", 470, 170)):
        preset = SignalCue(
            step_duration_hint=1 / 3, line_edge=edge,
            direction="right_to_left" if edge == "above" else "left_to_right",
        )
        marker = LyricCue("pickup", "lamps", placement="independent" if edge else "inline")
        track = sample_track(line)
        scene.add(replace(track, region=Rect(left, 0, width, HEIGHT),
                          size=22, cues={"lamps": preset}, line_cues={line.id: (marker,)}))
    return scene


def gradient_outline(document: Document | None = None) -> Scene:
    if document is None:
        scene = Scene(width=WIDTH, height=HEIGHT, end=4)
        base = sample_track(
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
        )
        base = replace(base, preview=0.2, tail=0.1)
    else:
        scene, base, _ = lettering_sample(document)
    px = base.size / 39
    return scene.add(replace(
        base, color=WHITE, highlight=WipeHighlight(color=CYAN),
        after_gradient=GRADIENT, secondary_outline=SecondaryOutline(2 * px, PINK),
    ))


def moving_gradient(text: str = "光る夜空") -> Scene:
    scene = Scene(width=WIDTH, height=HEIGHT, end=4)
    gradient = DrawGradient(fill=((0, CYAN), (64, PINK)))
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
            font="Noto Sans CJK JP",
            bold=True,
            size=58,
            gradient=gradient,
            position=Vec2(WIDTH / 2, HEIGHT / 2),
            motion=Motion.shader("bob"),
        )
    )


def replacement_reflow() -> Scene:
    """Move the suffix and its ruby when a narrower word takes over."""
    line = sample_line(("HOSHI", .92), ("を", .33), ("探|さが", .44), ("す", .65), start=.55)
    edit = LyricReplacement(
        LyricSpan.text(line.id, "HOSHI"), "ほし", at="release",
        layout="reflow", reflow_duration=.35,
    )
    track = replace(sample_track(line), size=58, preview=.45, tail=.35,
                    highlight=WipeHighlight(color=GOLD), replacements=(edit,))
    return Scene(width=WIDTH, height=HEIGHT, end=3.25).add(track)


def independent_wipes() -> Scene:
    """Time a lead and a delayed answer on different parts of the same ink."""
    line = sample_line(("声|こえ", .38), ("を", .22), ("重|かさ", .42), ("ね", .28), ("て", .8), start=0.8)
    word = LyricSpan.text(line.id, "重ねて")
    lead = LyricWipe(word, 1.4, 2.9, GOLD)
    reply = LyricWipe(word, 1.94, 3.15, CYAN, target="outline")
    track = replace(
        sample_track(line), size=57, preview=0.7, border=3.6, bold=True,
        outline_color=Color.hex("#334561"),
        highlight=WipeHighlight(color=GOLD, feather=3),
        wipes=(lead, reply),
    )
    return Scene(width=WIDTH, height=HEIGHT, end=3.53).add(track)


def circumscribe() -> Scene:
    """Sweep a short stroke around a selected word at its onset."""
    line = sample_line(("星|ほし", .52), ("の", .25), ("声|こえ", 1.15), start=.85)
    track = replace(sample_track(line), size=70, highlight=WipeHighlight(color=GOLD))
    scene = Scene(width=WIDTH, height=HEIGHT, start=1.15, end=2.85).add(track)
    word = LyricSpan.text(line.id, "声")
    hit = scene.measure(track, {"word": word})["word"]
    box = hit.body_ink_bounds()
    width, height = box.width + 18, box.height + 14
    onset = hit.timing[0]
    scene.register_material(
        ShaderPaint(
            "frame_sweep",
            """
fn shade(ink: vec4<f32>, ctx: KaraPaintContext, width: f32, height: f32) -> vec4<f32> {
    let size = vec2<f32>(width, height);
    let p = ctx.local + size * 0.5;
    let on_frame = clamp(p, vec2<f32>(0.0), size);
    let edges = abs(vec4<f32>(p.y, width - p.x, height - p.y, p.x));
    let perimeter = 2.0 * (width + height);

    // Measure clockwise from the top-left corner along the nearest edge.
    var distance = perimeter - on_frame.y;
    if edges.x <= min(edges.y, min(edges.z, edges.w)) {
        distance = on_frame.x;
    } else if edges.y <= min(edges.z, edges.w) {
        distance = width + on_frame.y;
    } else if edges.z <= edges.w {
        distance = 2.0 * width + height - on_frame.x;
    }

    // Start with the leading tip at zero and end with the tail past the frame.
    let length = 0.32 * perimeter;
    let head = ctx.progress * (perimeter + length);
    let tail = head - length;
    let mask = smoothstep(tail, tail + length * 0.45, distance)
             * (1.0 - smoothstep(head - 2.0, head, distance));
    return vec4<f32>(ink.rgb, ink.a * mask);
}
""",
        )
    )
    return scene.add(
        PathDraw(
            VectorPath.rectangle(width, height), onset, onset + .90,
            position=box.center,
            brush=Brush(color=Color(0, 0, 0, 0), filled=False, border=2, outline_color=CYAN),
            materials=(MaterialClip("frame_sweep", arguments=(width, height), target="all"),),
        )
    )


def contour_highlight() -> Scene:
    """Let the sung color follow the moving front on each glyph."""
    line = sample_line(("星|ほし", .52), ("の", .25), ("声|こえ", 1.15), start=.85)
    track = replace(
        sample_track(line), size=70, color=Color.hex("#9ca9c0"),
        highlight=ContourHighlight(
            CYAN,
            scanline=Scanline(color=Color.hex("#fff1c8"), width=em(.2), softness=em(.075), strength=.92),
        ),
    )
    return Scene(width=WIDTH, height=HEIGHT, start=.65, end=2.98).add(track)


def lyric_fragments() -> Scene:
    """Split the selected ink after a held note."""
    line = sample_line(("闇|やみ", .28), ("を", .20), ("裂|さ", .31), ("く", .90), ("光|ひかり", .88), start=.66)
    word = LyricSpan.text(line.id, "裂く")
    track = replace(sample_track(line), size=56, preview=.55, tail=.32, bold=True,
                    highlight=WipeHighlight(color=GOLD, feather=3))
    measured = Scene(width=WIDTH, height=HEIGHT).add(track).measure(track, {"word": word})["word"]
    tilt = .14
    fragments = []
    for cell in measured.body:
        halves = []
        for side in (-1, 1):
            clip = FragmentClip(Vec2(tilt, 1), origin=cell.local_center,
                                maximum=0 if side < 0 else None, minimum=0 if side > 0 else None)
            slide = Motion((Keyframe(0, easing="ease_out"),
                            Keyframe(.15, x=side * 12, y=side * 8, rotation=side * 5, easing="smooth"),
                            Keyframe(.62, x=side * 24, y=side * 20, rotation=side * 9, opacity=0)))
            halves.append(LyricFragment(None, slide, clip=clip))
        fragments.append(LyricEffect(cell.body_span, target="body", relative_to=word,
                                     clock="release", fragments=tuple(halves)))
    fragments.append(LyricEffect(
        word, target="ruby", relative_to=word, clock="release",
        motion=Motion((Keyframe(0), Keyframe(.22), Keyframe(.62, opacity=0))),
    ))
    return Scene(width=WIDTH, height=HEIGHT, end=3.45).add(replace(track, effects=tuple(fragments)))


def same_row_morph() -> Scene:
    """Morph between two phrases in their shared row."""
    first = sample_line(("星|ほし", .35), ("の", .18), ("声|こえ", .37), start=1.0)
    second = sample_line(("風|かぜ", .39), ("の", .22), ("音|おと", .37), start=3.1, line_id="second")
    track = replace(sample_track(first, second), size=60, preview=.82, tail=.36,
                    transitions=TransitionPreset(enter="tracking_in", exit="char_fade", morph=.38))
    return Scene(width=WIDTH, height=HEIGHT, end=4.3).add(track)


def matching_shapes(*, transform_mismatches: bool = False) -> Scene:
    """Move matching glyph outlines as lyrics hand off within one row."""
    first = sample_line(("星|ほし", .35), ("の", .18), ("声|こえ", .42), start=.55)
    second = sample_line(
        ("夜|よ", .22), ("空|ぞら", .22), ("に", .14),
        ("光|ひか", .23), ("る", .13), ("星|ほし", .25),
        start=2.9, line_id="second",
    )
    track = replace(
        sample_track(first, second), size=48, preview=.5, tail=.65,
        anchor="top", region=Rect(0, 54, WIDTH, HEIGHT - 54),
        transitions=TransitionPreset(
            morph=.9, morph_matching="shape",
            morph_transform_mismatches=transform_mismatches,
        ),
    )
    return Scene(width=WIDTH, height=HEIGHT, end=4.9).add(track)


def stipple_wake() -> Scene:
    """Release matte stipple particles along the moving wipe front."""
    line = sample_line(
        ("星|ほし", .48), ("の", .22), ("声|こえ", .60),
        ("が", .20), ("響|ひび", .58), ("く", .52), start=.55,
    )
    palette = (Color.hex("#f6f3ec"), Color.hex("#d97757"), Color.hex("#b5ada2"))
    track = replace(
        sample_track(line),
        font="Noto Serif CJK JP",
        size=60,
        color=Color.hex("#cfc6b8"),
        outline_color=Color.hex("#1c1a18"),
        highlight=WipeHighlight(
            color=Color.hex("#f3aa80"),
            front_color=Color.hex("#d97757"),
            feather=em(.16),
            wake=StippleWake(colors=palette, density=1.15, seed=7),
        ),
    )
    return Scene(width=WIDTH, height=HEIGHT, start=.45, end=3.55).add(track)


def stipple_dissolve() -> Scene:
    """Peel swept glyphs into drifting matte stipple particles."""
    line = sample_line(
        ("星|ほし", .45), ("の", .22), ("声|こえ", .55),
        ("が", .20), ("溶|と", .52), ("け", .28), ("る", .42), start=.50,
    )
    palette = (Color.hex("#f6f3ec"), Color.hex("#d97757"), Color.hex("#b5ada2"))
    track = replace(
        sample_track(line),
        font="Noto Serif CJK JP",
        size=56,
        tail=1.45,
        color=Color.hex("#cfc6b8"),
        outline_color=Color.hex("#1c1a18"),
        highlight=WipeHighlight(
            color=Color.hex("#f3aa80"),
            front_color=Color.hex("#d97757"),
            feather=em(.14),
            dissolve=StippleDissolve(
                delay=.40,
                feather=.14,
                colors=palette,
                drift=Vec2(48.0, -70.0),
                density=1.1,
                lifetime=1.1,
                seed=11,
            ),
        ),
    )
    return Scene(width=WIDTH, height=HEIGHT, start=.40, end=4.35).add(track)


def stipple_morph() -> Scene:
    """Dissolve outgoing lyrics into stipple particles that form the next line."""
    first = sample_line(("星|ほし", .35), ("の", .18), ("声|こえ", .37), start=.85)
    second = sample_line(("風|かぜ", .39), ("の", .22), ("音|おと", .37), start=3.05, line_id="second")
    track = replace(
        sample_track(first, second),
        font="Noto Serif CJK JP",
        size=60,
        preview=.75,
        tail=.36,
        transitions=TransitionPreset(
            enter="fade",
            exit="fade",
            morph=.75,
            morph_style="stipple",
            morph_accent=Color.hex("#d97757"),
        ),
    )
    return Scene(width=WIDTH, height=HEIGHT, start=.55, end=4.20).add(track)


def stipple_vignette() -> Scene:
    """Gather matte particles into a breathing silhouette and morph into the next motif."""
    vignette = StippleVignette(
        (
            StippleMotif(
                VectorPath.star(5, outer_radius=74, inner_radius=31),
                0.2,
                1.6,
                transition=0.65,
                color=Color.hex("#f6f3ec"),
                accent=Color.hex("#d97757"),
            ),
            StippleMotif(
                VectorPath.star(4, outer_radius=74, inner_radius=26),
                1.6,
                3.2,
                color=Color.hex("#d97757"),
                accent=Color.hex("#82a5b8"),
            ),
        ),
        position=Vec2(WIDTH / 2, HEIGHT / 2),
        dots=240,
        ambient_dots=48,
        breath_bpm=108.0,
        seed=5,
    )
    return Scene(width=WIDTH, height=HEIGHT, start=0.2, end=3.2).add(vignette)


def lettering_sample(document: Document | None) -> tuple[Scene, Track, float]:
    """Keep the preview text fixed while allowing the style to take timed lyrics."""
    if document is None:
        line = sample_line(
            ("星|ほし", .35), ("の", .18), ("声|こえ", .52),
            ("が", .20), ("響|ひび", .55), ("く", .68), start=.50,
        )
        return (
            Scene(width=WIDTH, height=HEIGHT, end=3.65),
            Track(source=(line,), anchor="center", rows=1, size=62,
                  ruby_size=24, preview=.5, tail=.56),
            1.0,
        )
    width, height = document.width, document.height
    size = 30 * min(width / WIDTH, height / HEIGHT)
    return (
        Scene(width=width, height=height),
        Track(source=document, size=size, ruby_size=size * 24 / 62, tail=.56),
        size / 62,
    )


def print_register(document: Document | None = None) -> Scene:
    """Shift one ink plate behind the face without moving the fitted readings."""
    scene, base, px = lettering_sample(document)
    face = replace(
        base, font="Noto Sans CJK JP", bold=True, spacing=3 * px,
        color=Color.hex("#ffeed0"), outline_color=Color.hex("#171b30"),
        border=1.7 * px, ruby_border=.9 * px,
        highlight=WipeHighlight(color=Color.hex("#51e1ce")),
    )
    # Keep the same row fit, border and wipe. Only the body casts coloured ink.
    clear = Color.hex("#00000000")
    plate = replace(
        face, layout_role="overlay", color=clear, outline_color=clear,
        ruby_color=clear, ruby_outline_color=clear,
        highlight=WipeHighlight(color=clear, ruby_color=clear),
        shadow=Vec2(-5 * px, 4 * px), ruby_shadow=Vec2(),
        shadow_color=Color.hex("#ff4967"),
    )
    grain = LyricEffect(
        LyricSpan(), target="body", clock="display",
        material=scene.dry_ink(scale=1.1, strength=.48, seed=3),
    )
    return scene.add(plate, replace(face, effects=(grain,)))


def fold_phases(angle: float, size: float) -> TransitionPreset:
    """Fold each timed unit and its readings about their shared pivot."""
    reach = .32 * size
    dx = reach * tan(radians(angle))
    opening = Motion((
        Keyframe(0, x=-dx, y=reach, scale_x=.08, rotation=angle, opacity=0),
        Keyframe(.44, x=-dx * .4, y=reach * .4, scale_x=.56, rotation=angle * .55,
                 easing="ease_out"),
        Keyframe(1),
    ))
    closing = Motion((
        Keyframe(0, easing="ease_in"),
        Keyframe(.56, x=dx * .4, y=-reach * .4, scale_x=.56, rotation=angle * .55),
        Keyframe(1, x=dx, y=-reach, scale_x=.08, rotation=angle, opacity=0),
    ))
    return TransitionPreset(
        enter=PhaseMotion((opening,), stagger=.48), enter_duration=.38,
        exit=PhaseMotion((closing,), stagger=.48), exit_duration=.32,
    )


def oblique_fold(document: Document | None = None) -> Scene:
    """Carry the slanted sweep axis through a quick fold and hard shadow."""
    scene, base, px = lettering_sample(document)
    angle = 19  # Match the italic wipe angle.
    depth = 6 * px
    track = replace(
        base, font="Noto Sans CJK JP", bold=True, italic=True,
        color=Color.hex("#e1eaff"), outline_color=Color.hex("#1f1646"),
        border=1.6 * px, ruby_border=.85 * px,
        shadow=Vec2(-depth * tan(radians(angle)), depth), ruby_shadow=Vec2(),
        shadow_color=Color.hex("#7543cd"),
        highlight=WipeHighlight(
            color=Color.hex("#cfff44"), angle=angle,
            scanline=Scanline(color=WHITE, width=6 * px, softness=1.5 * px),
        ),
        transitions=fold_phases(angle, base.size),
    )
    return scene.add(track)


def shape_handoff(document: Document | None = None) -> Scene:
    """Move repeated shapes between successive phrases occupying a single row."""
    if document is None:
        first = sample_line(("星|ほし", .42), ("の", .18), ("声|こえ", .45), start=.5)
        second = sample_line(
            ("星|ほし", .35), ("の", .19), ("光|ひかり", .65), ("へ", .35),
            start=2.95, line_id="reply",
        )
        scene = Scene(width=WIDTH, height=HEIGHT, end=5)
        base = Track((first, second), anchor="center", size=64, ruby_size=24)
    else:
        scene, base, _ = lettering_sample(document)
    track = replace(
        base, rows=1, font="Noto Serif CJK JP", bold=True,
        preview=.55, tail=.42, spacing=base.size * .08,
        color=Color.hex("#eadbff"), outline_color=Color.hex("#291e46"),
        border=.024 * base.size, ruby_border=.012 * base.size,
        highlight=WipeHighlight(color=Color.hex("#ffadbc")),
        transitions=TransitionPreset(
            morph=.8, morph_matching="shape", morph_transform_mismatches=True,
        ),
    )
    return scene.add(track)


def add_badges(scene: Scene, track: Track) -> Scene:
    """Measure timed words in one batch, then paint behind the body only."""
    probe = Scene(width=scene.width, height=scene.height).add(track)
    lines = probe.layout(include_syllables=True).tracks[0].lines
    spans = {
        f"{line.id}:{unit.index}": LyricSpan(line.id, bounds=unit.body_range)
        for line in lines for unit in line.syllables
    }
    words = probe.measure(track, spans, target="body", include_spacing=True)
    for line in lines:
        for unit in line.syllables:
            word = words[f"{line.id}:{unit.index}"]
            if not any(cell.ink for cell in word.body):
                continue
            box = word.body_ink_bounds()
            pad = line.em_size * .05
            height = min(box.height * .52, line.em_size * .38)
            shape = VectorPath.rectangle(box.width + 2 * pad, height)
            center = Vec2(box.center.x, box.bottom - height / 2 + pad)
            for segment in unit.segments:
                start = max(segment.start, line.display.start)
                stop = min(segment.end, line.display.end)
                if stop > start:
                    scene.add(PathDraw(
                        shape, start, stop, position=center,
                        brush=Brush(color=Color.hex("#e32f78")),
                    ))
    return scene.add(track)


def lyric_badge(document: Document | None = None) -> Scene:
    """Stamp a raspberry bar behind the lower strokes of the current word."""
    scene, base, px = lettering_sample(document)
    if document is None:
        phrase = sample_line(
            ("夜空|よぞら", .95), ("に", .2), ("響|ひび", .66), ("く", .6), start=.5,
        )
        base = replace(base, source=(phrase,))
    track = replace(
        base, font="Noto Sans CJK JP", bold=True, spacing=3 * px,
        color=Color.hex("#b4c2d8"), outline_color=Color.hex("#1c1025"),
        border=1.4 * px, ruby_border=.8 * px,
        highlight=SwitchHighlight(color=Color.hex("#fff5d5")),
    )
    return add_badges(scene, track)


def press_on_crossing(hit: SweepHit) -> Animation | tuple[()]:
    """Centre a short compression on the actual fill crossing."""
    duration = min(.22, hit.timing.duration)
    if duration <= 0:
        return ()
    # Offset the scale about the fitted baseline so the foot stays planted.
    height = hit.target.baseline - hit.target.origin.y
    press = Motion((
        Keyframe(0, easing="smooth"),
        Keyframe(.5, y=.22 * height, scale_y=.78, easing="ease_out"),
        Keyframe(.82, y=-.04 * height, scale_y=1.04, easing="smooth"),
        Keyframe(1),
    ))
    return press.at(hit.timing.center - duration / 2, duration=duration)


def sweep_press(document: Document | None = None) -> Scene:
    """Compress and release each body glyph while its reading stays still."""
    scene, base, px = lettering_sample(document)
    track = replace(
        base, font="Noto Sans CJK JP", bold=True,
        color=Color.hex("#dceaff"), outline_color=Color.hex("#15386c"),
        border=2 * px, ruby_border=px,
        highlight=WipeHighlight(color=Color.hex("#ffc536"), feather=2 * px),
        bindings=(SweepBinding(LyricSpan(), press_on_crossing),),
    )
    return scene.add(track)


def ink_dust(document: Document | None = None) -> Scene:
    """Lift warm dust from the moving edge of serif strokes."""
    scene, base, px = lettering_sample(document)
    amber = Color.hex("#ffb765")
    track = replace(
        base,
        font="Noto Serif CJK JP",
        bold=True,
        color=Color.hex("#efe7d6"),
        outline_color=Color.hex("#241c27"),
        border=1.4 * px,
        ruby_border=.8 * px,
        highlight=WipeHighlight(
            color=amber,
            front_color=Color.hex("#ff8054"),
            feather=6 * px,
            wake=StippleWake(
                colors=(amber, Color.hex("#fff3c7"), Color.hex("#ff8054")),
                density=1.15, lifetime=.44, spread=.85, seed=7, include_ruby=False,
            ),
        ),
    )
    return scene.add(track)


def mint_unwrite(document: Document | None = None) -> Scene:
    """Erase the sung contours one glyph behind a horizontal wipe."""
    scene, base, px = lettering_sample(document)
    if document is None:
        scene.end = 3.9  # Include the last tail step and the full erasure.
    track = replace(
        base,
        font="Noto Sans CJK JP",
        bold=True,
        color=Color.hex("#cedcf9"),
        outline_color=Color.hex("#182242"),
        border=1.8 * px,
        ruby_border=.9 * px,
        tail=0,
        highlight=WipeHighlight(color=Color.hex("#69f1da"), feather=2 * px),
        transitions=TransitionPreset(
            enter="write", enter_duration=.45,
            exit="unwrite", exit_timing=PostSweep(lag=1), exit_duration=.64,
        ),
    )
    return scene.add(track)


def lollipop(document: Document | None = None) -> Scene:
    """Round candy lettering with a cream rim, a hard shadow and a light note bounce."""
    font = "Zen Maru Gothic Black"
    if resolve_font(font).get("match") == "fallback":
        raise ValueError(f"Install {font} to use the Lollipop style")
    scene, base, px = lettering_sample(document)
    track = replace(
        base,
        font=font,
        spacing=2.5 * px,
        color=Color.hex("#a9edff"),
        gradient=Gradient(((0, Color.hex("#a9edff")), (1, Color.hex("#4676cf")))),
        after_gradient=Gradient(((0, Color.hex("#ffd4ec")), (1, Color.hex("#ed4e98")))),
        border=4.2 * px,
        ruby_border=1.5 * px,
        outline_color=Color.hex("#fff4db"),
        secondary_outline=SecondaryOutline(1.3 * px, Color.hex("#653658")),
        shadow=Vec2(4.5 * px, 6.5 * px),
        shadow_color=Color.hex("#a95580"),
        highlight=WipeHighlight(color=Color.hex("#ffaacb"), feather=3 * px,
                                pulse=ScalePulse(peak=1.09, peak_at=.27)),
        transitions=TransitionPreset(enter="rise", enter_duration=.26, exit_duration=.24),
    )
    return scene.add(track)


def coral_italic(document: Document | None = None) -> Scene:
    """An italic sans with a fine coral scan front and quick horizontal motion."""
    scene, base, px = lettering_sample(document)
    track = replace(
        base,
        font="Noto Sans CJK JP",
        bold=True,
        italic=True,
        color=Color.hex("#e3ebf3"),
        outline_color=Color.hex("#45202d"),
        border=1.7 * px,
        shadow=Vec2(3.5 * px, 3.5 * px),
        shadow_color=Color.hex("#853247"),
        highlight=WipeHighlight(
            color=Color.hex("#ff825f"),
            angle=19,
            feather=3 * px,
            scanline=Scanline(color=Color.hex("#fff1c8"), width=8 * px, softness=2 * px),
        ),
        transitions=TransitionPreset(enter="slide_in", exit="slide_out",
                                     enter_duration=.21, exit_duration=.23),
    )
    return scene.add(track)


def porcelain_mincho(document: Document | None = None) -> Scene:
    """A pale Mincho face, a shaded jade sweep and a soft offset shadow."""
    scene, base, px = lettering_sample(document)
    ink = Color.hex("#f8f1dc")
    jade = Color.hex("#7bd8c9")
    track = replace(
        base,
        font="Noto Serif CJK JP",
        bold=True,
        color=ink,
        outline_color=Color.hex("#152d37"),
        border=1.1 * px,
        ruby_border=.65 * px,
        highlight=WipeHighlight(color=jade, feather=12 * px),
        after_gradient=Gradient(((0, Color.hex("#d5fff1")), (1, Color.hex("#4da99d")))),
        transitions=TransitionPreset(enter_duration=.34, exit_duration=.45),
    )
    clear = Color.hex("#00000000")
    shadow = replace(
        track,
        layout_role="overlay",
        color=clear,
        ruby_color=clear,
        outline_color=clear,
        ruby_outline_color=clear,
        highlight=None,
        after_gradient=None,
        shadow=Vec2(3 * px, 7 * px),
        shadow_color=Color.hex("#050c16"),
        blur=7 * px,
    )
    return scene.add(shadow, track)


HOLO_WGSL = """
fn shade(ink: vec4<f32>, ctx: KaraPaintContext, speed: f32, sat: f32, sheen: f32) -> vec4<f32> {
    let phase = ctx.screen.x * 0.018 + ctx.screen.y * 0.025 - ctx.time * speed;
    let rainbow = 0.55 + 0.45 * cos(phase + vec3<f32>(0.0, 2.094, 4.188));
    let pearl = mix(vec3<f32>(0.92, 0.96, 1.0), rainbow, sat);
    let spec = pow(0.5 + 0.5 * sin(ctx.screen.x * 0.045 - ctx.time * speed * 1.4), 6.0);
    return vec4<f32>(mix(pearl, vec3<f32>(1.0), spec * sheen), ink.a);
}
"""


def cyber_neon(document: Document | None = None) -> Scene:
    """Dark core lettering with cyan neon tubes that ignite into magenta."""
    scene, base, px = lettering_sample(document)
    track = replace(
        base,
        font="Noto Sans CJK JP",
        bold=True,
        spacing=4 * px,
        color=Color.hex("#161e36"),
        outline_color=Color.hex("#3ef2ff"),
        border=2.4 * px,
        ruby_border=1.1 * px,
        glow=Glow(Color.hex("#22d3ee"), border=3.2 * px, blur=8 * px, opacity=0.75),
        after_glow=Glow(Color.hex("#ff3ec9"), border=4 * px, blur=10 * px, opacity=0.9),
        after_gradient=Gradient(((0, Color.hex("#ff73e6")), (1, Color.hex("#8b5cf6")))),
        stroke_flash=True,
        highlight=WipeHighlight(
            color=Color.hex("#ff4fd8"),
            outline_color=Color.hex("#ffe4fb"),
            feather=5 * px,
            scanline=Scanline(color=Color.hex("#ffffff"), width=10 * px, softness=4 * px),
        ),
        transitions=TransitionPreset(
            enter="glow_in",
            exit="glow_out",
            enter_duration=0.28,
            exit_duration=0.32,
        ),
    )
    return scene.add(track)


def sakura_breeze(document: Document | None = None) -> Scene:
    """Warm Mincho lettering washed in sakura pink with drifting note-onset petals."""
    scene, base, px = lettering_sample(document)
    track = replace(
        base,
        font="Noto Serif CJK JP",
        bold=True,
        spacing=2.5 * px,
        color=Color.hex("#fff5f7"),
        outline_color=Color.hex("#5c3342"),
        border=1.5 * px,
        ruby_border=0.8 * px,
        after_gradient=Gradient(((0, Color.hex("#ffd6e5")), (1, Color.hex("#f472b6")))),
        after_glow=Glow(Color.hex("#f9a8d4"), border=2.5 * px, blur=7 * px, opacity=0.7),
        highlight=WipeHighlight(
            color=Color.hex("#f472b6"),
            feather=14 * px,
            front_color=Color.hex("#fff7d6"),
        ),
        particles=ParticlePreset(
            "petal",
            size=0.45,
            rate=10,
            seed=7,
            colors=(Color.hex("#ffc2d4"), Color.hex("#ff9ebb"), Color.hex("#fff0f5")),
        ),
        transitions=TransitionPreset(
            enter="wave_in",
            exit="char_fade",
            enter_duration=0.38,
            exit_duration=0.36,
        ),
    )
    return scene.add(track)


def gold_foil(document: Document | None = None) -> Scene:
    """Cinematic serif lettering with metallic champagne foil and twin gold rims."""
    scene, base, px = lettering_sample(document)
    track = replace(
        base,
        font="Noto Serif CJK JP",
        bold=True,
        spacing=5 * px,
        color=Color.hex("#b8c1d1"),
        outline_color=Color.hex("#0d0f17"),
        border=2.0 * px,
        ruby_border=0.9 * px,
        secondary_outline=SecondaryOutline(1.4 * px, Color.hex("#6b5426")),
        after_secondary_outline=SecondaryOutline(1.6 * px, Color.hex("#f5d482")),
        after_gradient=Gradient((
            (0.0, Color.hex("#fff6d1")),
            (0.52, Color.hex("#e6b655")),
            (1.0, Color.hex("#9e6b1e")),
        )),
        after_glow=Glow(Color.hex("#f6c453"), border=3 * px, blur=8 * px, opacity=0.65),
        highlight=WipeHighlight(
            color=Color.hex("#e6b655"),
            angle=15,
            feather=6 * px,
            scanline=Scanline(color=Color.hex("#fffbeb"), width=12 * px, softness=5 * px),
        ),
        transitions=TransitionPreset(
            enter="tracking_in",
            exit="fade",
            enter_duration=0.40,
            exit_duration=0.38,
        ),
    )
    return scene.add(track)


def holo_prism(document: Document | None = None) -> Scene:
    """Iridescent WGSL holographic sheen revealed by the karaoke wipe."""
    scene, base, px = lettering_sample(document)
    scene.register_material(ShaderPaint("holo_prism", HOLO_WGSL))
    clip = MaterialClip(
        "holo_prism",
        wipe_mix=0.0,
        arguments=(
            PaintInput("flow_speed", 2.6),
            PaintInput("prism_sat", 0.85),
            PaintInput("sheen", 0.55),
        ),
    )
    track = replace(
        base,
        font="Noto Sans CJK JP",
        bold=True,
        spacing=2 * px,
        color=Color.hex("#e2ecff"),
        outline_color=Color.hex("#202a44"),
        border=2.4 * px,
        ruby_border=1.0 * px,
        secondary_outline=SecondaryOutline(1.2 * px, Color.hex("#93c5fd")),
        after_glow=Glow(Color.hex("#a5f3fc"), border=3 * px, blur=8 * px, opacity=0.7),
        highlight=WipeHighlight(color=Color.hex("#ffffff"), feather=10 * px),
        particles=ParticlePreset("twinkle", size=0.36, rate=8, seed=12),
        effects=(LyricEffect(LyricSpan(), material=clip, clock="display"),),
        transitions=TransitionPreset(
            enter="tilt_pop",
            exit="scatter_out",
            enter_duration=0.30,
            exit_duration=0.34,
        ),
    )
    return scene.add(track)


def retro_arcade(document: Document | None = None) -> Scene:
    """Punchy rhythm-game onset colour switch with comic outline and note bursts."""
    font = "Zen Maru Gothic Black"
    if resolve_font(font).get("match") == "fallback":
        raise ValueError(f"Install {font} to use the Retro Arcade style")
    scene, base, px = lettering_sample(document)
    track = replace(
        base,
        font=font,
        spacing=3 * px,
        color=Color.hex("#f8fafc"),
        outline_color=Color.hex("#141229"),
        border=3.8 * px,
        ruby_border=1.4 * px,
        secondary_outline=SecondaryOutline(2.2 * px, Color.hex("#22d3ee")),
        after_secondary_outline=SecondaryOutline(2.4 * px, Color.hex("#ff3b6b")),
        shadow=Vec2(5 * px, 6 * px),
        shadow_color=Color.hex("#3b1d5e"),
        stroke_flash=True,
        highlight=SwitchHighlight(
            color=Color.hex("#ffe64d"),
            outline_color=Color.hex("#2a0e37"),
        ),
        particles=ParticlePreset(
            "note",
            size=0.42,
            rate=8,
            seed=9,
            colors=(Color.hex("#ffe64d"), Color.hex("#22d3ee"), Color.hex("#ff3b6b")),
        ),
        transitions=TransitionPreset(
            enter="stretch_in",
            exit="spin_flip",
            enter_duration=0.26,
            exit_duration=0.30,
        ),
    )
    return scene.add(track)


def winter_frost(document: Document | None = None) -> Scene:
    """Translucent ice-blue Mincho with wide feathered aurora sweep and drifting snow."""
    scene, base, px = lettering_sample(document)
    track = replace(
        base,
        font="Noto Serif CJK JP",
        bold=True,
        spacing=3.5 * px,
        color=Color.hex("#cce8f4"),
        outline_color=Color.hex("#1e3a5f"),
        border=1.4 * px,
        ruby_border=0.7 * px,
        glow=Glow(Color.hex("#7dd3fc"), border=2.2 * px, blur=6 * px, opacity=0.45),
        after_glow=Glow(Color.hex("#e0f2fe"), border=3.8 * px, blur=10 * px, opacity=0.85),
        after_gradient=Gradient((
            (0.0, Color.hex("#ffffff")),
            (0.55, Color.hex("#7dd3fc")),
            (1.0, Color.hex("#818cf8")),
        )),
        highlight=WipeHighlight(color=Color.hex("#e0f2fe"), feather=18 * px),
        particles=ParticlePreset(
            "snow",
            size=0.42,
            rate=9,
            seed=3,
            colors=(Color.hex("#ffffff"), Color.hex("#bae6fd"), Color.hex("#e0f2fe")),
        ),
        transitions=TransitionPreset(
            enter="char_fade",
            exit="char_fade",
            enter_duration=0.40,
            exit_duration=0.45,
        ),
    )
    return scene.add(track)


FROSTED_RIPPLE_WGSL = """
fn shade(material: vec4<f32>, ctx: KaraPaintContext, cutoff: f32) -> vec4<f32> {
    let dist = max(length(ctx.local), 0.0001);
    let cos_theta = abs(ctx.local.x) / dist;
    let fade = smoothstep(cutoff, 1.0, cos_theta);
    return vec4<f32>(material.rgb, material.a * fade);
}
"""


def frosted_coral(document: Document | None = None) -> Scene:
    """Translucent frosted-silver Mincho sweeping into coral-rimmed white with optical arc ripples."""
    scene, base, px = lettering_sample(document)
    clear = Color.rgb(0, 0, 0, 0)
    border = 1.3 * px
    ruby_border = 0.75 * px
    feather = 22.0 * px
    ruby_feather = 11.0 * px
    fade = TransitionPreset(
        enter="fade",
        exit="fade",
        enter_duration=0.30,
        exit_duration=0.35,
    )

    # Keep the lyrics and ruby aligned across all three layers.
    base = replace(
        base,
        font="Noto Serif CJK JP",
        bold=True,
        border=border,
        ruby_border=ruby_border,
        transitions=fade,
    )

    aura = replace(
        base,
        id="frosted-aura",
        layout_role="overlay",
        color=clear,
        ruby_color=clear,
        outline_color=clear,
        ruby_outline_color=clear,
        glow=Glow(Color.hex("#ee6276"), border=2.2 * px, blur=12.0 * px, opacity=0.0),
        highlight=WipeHighlight(
            color=clear,
            ruby_color=clear,
            outline_color=clear,
            ruby_outline_color=clear,
            feather=feather,
            ruby_feather=ruby_feather,
        ),
        after_glow=Glow(Color.hex("#ee6276"), border=2.2 * px, blur=12.0 * px, opacity=0.58),
        blend_glow=True,
    )

    shadow = replace(
        base,
        id="frosted-shadow",
        layout_role="overlay",
        blur=2.6 * px,
        color=clear,
        ruby_color=clear,
        outline_color=clear,
        ruby_outline_color=clear,
        shadow=Vec2(2.0 * px, 3.0 * px),
        shadow_color=Color.hex("#12101a").with_alpha(90),
        highlight=WipeHighlight(
            color=clear,
            ruby_color=clear,
            outline_color=clear,
            ruby_outline_color=clear,
            feather=feather,
            ruby_feather=ruby_feather,
        ),
    )

    face = replace(
        base,
        id="frosted-face",
        color=Color.hex("#eef3fc").with_alpha(96),
        ruby_color=Color.hex("#eef3fc").with_alpha(105),
        outline_color=Color.hex("#eef4ff").with_alpha(115),
        ruby_outline_color=Color.hex("#eef4ff").with_alpha(105),
        gradient=Gradient(
            stops=(
                (0.0, Color.hex("#dce6f4").with_alpha(72)),
                (0.55, Color.hex("#eef3fc").with_alpha(96)),
                (1.0, Color.hex("#ffffff").with_alpha(135)),
            ),
            axis="vertical",
            target="fill",
        ),
        glow=Glow(Color.hex("#cc4252"), border=1.8 * px, blur=3.8 * px, opacity=0.0),
        highlight=WipeHighlight(
            color=Color.hex("#ffffff"),
            ruby_color=Color.hex("#ffffff"),
            outline_color=Color.hex("#c23e4e").with_alpha(235),
            ruby_outline_color=Color.hex("#c23e4e").with_alpha(225),
            feather=feather,
            ruby_feather=ruby_feather,
        ),
        after_glow=Glow(Color.hex("#cc4252"), border=1.8 * px, blur=3.8 * px, opacity=0.92),
        blend_glow=True,
    )

    measured = Scene(width=scene.width, height=scene.height).add(face).layout(include_syllables=True)
    scene.register_path("frosted_ripple_ring", VectorPath.circle(110.0 * px))
    scene.register_material(ShaderPaint(name="frosted_ripple_fade", wgsl=FROSTED_RIPPLE_WGSL))

    ripple_brush = Brush(
        color=clear,
        outline_color=Color.hex("#fcecf0").with_alpha(190),
        border=2.2 * px,
        blur=1.0 * px,
        filled=False,
    )
    ripple_clip = (MaterialClip(program="frosted_ripple_fade", arguments=(0.62,), target="all"),)

    for track_layout in measured.tracks:
        for line in track_layout.lines:
            for idx, syllable in enumerate(line.syllables):
                if idx % 2 != 0:
                    continue
                onset, _ = syllable.timing
                start = max(0.0, onset - 0.06)
                end = start + 1.15
                center = Vec2(
                    syllable.bounds.x + syllable.bounds.width * 0.5,
                    syllable.bounds.y + syllable.bounds.height * 0.5,
                )
                tilt = -6.0 if (idx % 4 == 0) else 9.0
                scene.add(
                    PathDraw(
                        shape="frosted_ripple_ring",
                        start=start,
                        end=end,
                        position=center,
                        rotation=tilt,
                        brush=ripple_brush,
                        materials=ripple_clip,
                        motion=Motion(
                            (
                                Keyframe(start, scale_x=0.68, scale_y=0.68, opacity=0.0, easing="ease_out"),
                                Keyframe(start + 0.16, scale_x=1.02, scale_y=1.02, opacity=0.84, easing="ease_out"),
                                Keyframe(end, scale_x=1.55, scale_y=1.55, opacity=0.0),
                            )
                        ),
                    )
                )

    return scene.add(aura, shadow, face)


CAPTION_ORIGIN = Vec2()
CAPTION_INK = Color.hex("#162457")
CAPTION_ACCENT = Color.hex("#327ce2")
CAPTION_HAZE = Color.hex("#48a4ff")


def puzzle_caption(
    lines: tuple[tuple[float, float, str, str, str], ...] = (
        (0, 2.3, "A voice", "A voice in the night", "夜空に響く声"),
        (2.3, 4.6, "Stars", "Stars above the sea", "海の上の星"),
    ),
    *,
    canvas: tuple[int, int] = (800, 240),
    origin: Vec2 = CAPTION_ORIGIN,
    scale: float = 1,
    fonts: tuple[str, str, str] = ("Pinyon Script", "Noto Serif CJK JP", "Noto Sans CJK JP"),
    ink: Color = CAPTION_INK,
    accent: Color = CAPTION_ACCENT,
    haze_color: Color = CAPTION_HAZE,
    transition: float = 1.0,
    meter_levels: tuple[tuple[int, ...], ...] = (),
    meter_speed: float = 1,
    emblem: VectorPath | None = None,
) -> Scene:
    """Place a continuous emblem and meter beside successive bilingual captions."""
    if not lines or scale <= 0 or transition <= 0 or meter_speed < 0:
        raise ValueError("Supply captions, positive scale and transition, and nonnegative meter speed")
    start, end = lines[0][0], lines[-1][1]
    previous = start
    for at, stop, title, body, _ in lines:
        if at < previous or stop <= at or not title.strip() or not body.strip():
            raise ValueError("Captions need ordered, non-overlapping intervals, a title and body")
        previous = stop
    for font in fonts if any(line[4].strip() for line in lines) else fonts[:2]:
        if resolve_font(font)["match"] == "fallback":
            raise ValueError(f"Install {font} or specify a different caption font")
    scene = Scene(width=canvas[0], height=canvas[1], start=start, end=end)
    scene.register_material(
        ShaderPaint(
            "caption_focus",
            """
fn shade(c: vec4<f32>, ctx: KaraPaintContext, row: f32,
         tick: f32, span: f32, scale: f32, tint: vec3<f32>) -> vec4<f32> {
    let t = ctx.time / tick;
    let left = (span - ctx.time) / tick;
    let x = ctx.local.x * scale;
    // The diffuse blue light fades after the strokes have come into focus.
    let haze = 1.0 - smoothstep(14.0, 31.0, t);
    let cool = mix(tint, vec3<f32>(1.0), 0.48);
    if row == 0.0 {
        let p = ctx.local * scale;
        let face = c.a*(1.0-smoothstep(0.0, 11.0, p.y));
        if left < 12.0 {
            let focus = (left+2.0)/12.0;
            let thin = smoothstep(0.50, 0.92, focus - 0.00047*x);
            let core = smoothstep(0.58 - 0.56*focus, 0.87 - 0.44*focus, ctx.coverage);
            return vec4<f32>(c.rgb, face*mix(core,1.0,thin)*smoothstep(0.0,0.53,focus));
        }
        if t >= 31.0 { return vec4<f32>(c.rgb, face); }
        // A soft shoulder around the dense ink keeps tips diffuse while the
        // downstrokes settle. Hold back thin joins until the last part of focus.
        let wash = 0.135*cos(p.x*0.035 + p.y*0.012 - 0.9) + 0.035*sin(p.x*0.17 - p.y*0.086);
        let tips = 0.27*smoothstep(-15.0, 2.0, p.y) + 0.17*smoothstep(44.0, 66.0, -p.y);
        let grain = 0.024*sin(p.x*0.81 + p.y*0.53)*sin(p.y*1.27);
        let drift = wash + grain - tips - 0.04*smoothstep(155.0, 286.0, x);
        let density = ctx.coverage + drift*(1.0-smoothstep(14.0, 21.0, t));
        let edge = 0.70 - 0.06*smoothstep(13.0, 23.0, t);
        let core = smoothstep(edge-0.32, edge+0.17, density);
        let joins = smoothstep(23.5, 29.0, t - 0.003*x);
        let strength = smoothstep(4.5, 16.5, t);
        let tintWeight = 0.70*(1.0-smoothstep(16.0, 27.0, t));
        return vec4<f32>(mix(c.rgb, tint, tintWeight), face*strength*mix(core, 1.0, joins));
    }
    let opacity = smoothstep(6.5, 27.0, t);
    let wipe = smoothstep(8.6, 11.4, left + x/42.0);
    if row == 2.0 {
        let foot = smoothstep(-22.0, 0.0, ctx.local.y*scale);
        let light = (0.37+0.26*foot)*haze;
        return vec4<f32>(mix(c.rgb, cool, light), c.a*opacity*wipe);
    }
    let advance = t-0.024*x;
    let upright = smoothstep(7.5, 13.0, advance);
    let ink = mix(tint, c.rgb, upright);
    return vec4<f32>(mix(ink, cool, 0.41*haze), c.a*smoothstep(3.9,6.4,advance)*opacity*wipe);
}
""",
        )
    )
    scene.register_material(
        ShaderPaint(
            "caption_meter",
            """
fn shade(c: vec4<f32>, ctx: KaraPaintContext, speed: f32, measured: f32) -> vec4<f32> {
    let i = floor(ctx.local.x / 15.0);
    let y = (76.0 - ctx.local.y) / 4.18;
    let phase = ctx.time * speed * (14.0 + i) + i * 4.3;
    let pulse = 0.5 + 0.5 * sin(phase + sin(phase*0.38));
    let gain = max(0.0, 1.0 - abs(i - 3.5) / 3.5);
    let level = select(1.0 + floor(20.0 * gain * pulse * pulse), measured, measured > 0.0);
    let lit = fract(ctx.local.x / 15.0) < 0.8 && fract(y) < 0.75 && (y < 1.0 || floor(y) < level);
    return vec4<f32>(c.rgb, select(0.0, c.a, lit));
}
""",
        )
    )
    wash = DrawGradient(((-34, ink), (-8, ink), (39, accent)))
    white = Color.hex("#ffffff")
    if emblem is None:
        # Two tabs and two sockets, with a continuous outline.
        emblem = VectorPath(
            (
                Contour(
                    Vec2(-29, -29),
                    (
                        (-9, -29),
                        (0, -29, -15, -46, 0, -46),
                        (15, -46, 0, -29, 9, -29),
                        (29, -29),
                        (29, -9),
                        (29, 0, 12, -15, 12, 0),
                        (12, 15, 29, 0, 29, 9),
                        (29, 29),
                        (9, 29),
                        (0, 29, 15, 46, 0, 46),
                        (-15, 46, 0, 29, -9, 29),
                        (-29, 29),
                        (-29, 9),
                        (-29, 0, -12, 15, -12, 0),
                        (-12, -15, -29, 0, -29, -9),
                    ),
                ),
            )
        )
    piece = PathDraw(emblem, start, end, Vec2(138, 76), rotation=38, gradient=wash)
    draws: list[PathDraw] = [
        PathDraw(
            VectorPath.rectangle(510, 124),
            start,
            end,
            Vec2(470, 125),
            brush=Brush(white, blur=24, opacity=0.66),
        ),
        replace(piece, gradient=None, brush=Brush(white, blur=12)),
        piece,
    ]
    scene.register_motion(
        ShaderMotion(
            "shard_drift",
            """
fn offset(p: f32, span: f32, phase: f32) -> vec2<f32> {
    return vec2<f32>(3.0*cos(p*span*2.0+phase), 4.0*sin(p*span*3.0+phase));
}
""",
            arity=2,
        )
    )
    for i, (x, y, angle) in enumerate(
        (
            (91, 33, 40),
            (105, 44, -19),
            (117, 132, -42),
            (138, 112, -12),
            (153, 108, 8),
            (170, 113, 0),
            (186, 115, 27),
        )
    ):
        shard = PathDraw(
            VectorPath.polygon(((-8, 0), (1, -2.6), (7, 0), (-1, 2.6))),
            start,
            end,
            Vec2(x, y),
            rotation=angle,
            motion=Motion(
                program="shard_drift",
                start=start,
                duration=end - start,
                parameters=(end - start, float(i)),
            ),
        )
        draws.extend(
            (replace(shard, brush=Brush(accent, border=2, outline_color=accent, blur=4)), shard)
        )
    clear = replace(ink, a=0)
    draws.append(
        PathDraw(
            VectorPath.rectangle(460, 2),
            start,
            end,
            Vec2(478, 130),
            gradient=DrawGradient(
                ((-230, clear), (-115, ink), (98, accent), (230, clear)), axis="horizontal"
            ),
        )
    )
    if meter_speed:

        def meter(at: float, stop: float, column: int, level: int) -> PathDraw:
            return PathDraw(
                VectorPath.rectangle(12 if level else 120, 76, centered=False),
                at,
                stop,
                Vec2(594 + 15 * column, 42),
                gradient=DrawGradient(((0, ink), (44, ink), (76, Color.hex("#aacbe9")))),
                materials=(MaterialClip("caption_meter", arguments=(meter_speed, float(level))),),
            )

        if meter_levels:
            if any(len(frame) != 8 or any(not 1 <= n <= 18 for n in frame) for frame in meter_levels):
                raise ValueError("Each meter frame needs eight heights in the range 1..18")
            step = (end - start) / len(meter_levels)
            for column, samples in enumerate(zip(*meter_levels, strict=True)):
                first = 0
                for index, level in enumerate(samples, 1):
                    if index == len(samples) or samples[index] != level:
                        draws.append(
                            meter(
                                max(start, start + (first - 0.5) * step),
                                end if index == len(samples) else start + (index - 0.5) * step,
                                column,
                                level,
                            )
                        )
                        first = index
        else:
            draws.append(meter(start, end, 0, 0))

    # Start the incoming haze during the preceding exit, even on very short cues.
    previous_span = 0.0
    previous = start
    for onset, stop, title, body, translation in lines:
        tick = min(transition / 30, (stop - onset) / 50)
        at = onset - min(11 * tick, previous_span / 2) if previous == onset else onset
        previous = stop
        previous_span = stop - onset
        span = stop - at
        for row, (text, font, x, y, h, w) in enumerate(
            (
                (title, fonts[0], 204, 110, 71, 382),
                (body, fonts[1], 267, 165, 26, 500),
                (translation, fonts[2], 267, 194, 22, 500),
            )
        ):
            if not text.strip():
                continue
            shape = VectorPath.from_text(text, font, size=h * 1.4)
            points = [(s[-2], s[-1]) for contour in shape.contours for s in contour.segments]
            if not points:
                raise ValueError(f"No visible contours for {text!r} in {font}")
            xs, ys = zip(*points, strict=True)
            width, height = max(xs) - min(xs), max(ys) - min(ys)
            # Align script capitals to a common baseline so descenders don't shrink the word.
            baseline = max(ys)
            if row == 0 and text.isascii():
                cap = VectorPath.from_text("I", font, size=h * 1.4)
                baseline = max(s[-1] for contour in cap.contours for s in contour.segments)
                height = max(h, baseline - min(ys))
            ratio = min(w / width, h / height)
            stretch = (1.07, 1.18, 1.03)[row]
            sx = min(w / width, ratio * stretch)
            # Hold the blue edge on the title and lift the translation toward the accent.
            top = (
                ink,
                Color.rgb(
                    (ink.r * 4 + accent.r) // 5, (ink.g * 4 + accent.g) // 5, (ink.b * 4 + accent.b) // 5
                ),
                accent,
            )[row]
            gradient = DrawGradient(((-height, top), (-height * 0.52, top), (0, accent)))
            outline = shape.translate(-min(xs), -baseline)
            path = PathDraw(
                outline,
                at,
                stop,
                Vec2(x, y),
                scale=Vec2(sx, ratio),
                gradient=gradient,
                brush=Brush(ink, border=0 if not row else 0.49, outline_color=top),
            )

            focus_clip = MaterialClip(
                "caption_focus",
                arguments=(float(row), tick, span, sx, ink if row == 0 else haze_color),
                target="all",
            )

            halo = replace(
                path,
                gradient=None,
                brush=Brush(haze_color if row else accent, blur=11),
                motion=Motion(
                    (
                        Keyframe(at + 4 * tick, opacity=0),
                        Keyframe(at + 13 * tick, opacity=0.25 if not row else 0.62),
                        Keyframe(at + 22 * tick, opacity=0.20 if not row else 0.68),
                        Keyframe(at + 32 * tick, opacity=0.18),
                        Keyframe(stop - 12 * tick, opacity=0.13),
                        Keyframe(stop - 5 * tick, opacity=0),
                    )
                ),
            )
            draws.append(halo)
            if row:
                draws.append(replace(halo, position=Vec2(x, y + 9), brush=Brush(haze_color, blur=12)))
            if row == 0:
                # Defocus hides hairlines before it erases heavy downstrokes.
                blur = VariableBlur(
                    (
                        (8 * tick, 4.6),
                        (17 * tick, 3.6),
                        (24 * tick, 1.8),
                        (30 * tick, 0),
                        (span - 12 * tick, 0),
                        (span - 5 * tick, 2.2),
                        (span, 4.6),
                    ),
                    axis="uniform",
                    max_blur=4.6,
                )
                draws.append(
                    replace(path, brush=replace(path.brush, variable_blur=blur), materials=(focus_clip,))
                )
                continue
            if row == 2:
                # The path baseline is zero. Resolve the tops first, then the feet.
                blur = VariableBlur(
                    (
                        (9 * tick, -1.38 * height),
                        (14 * tick, -0.60 * height),
                        (18 * tick, 0.10 * height),
                        (23 * tick, 0.7 * height),
                    ),
                    max_blur=6.7,
                    feather=height * 1.22,
                )
                draws.append(
                    replace(
                        path,
                        brush=replace(path.brush, variable_blur=blur),
                        materials=(focus_clip,),
                        motion=Motion(
                            (
                                Keyframe(at, x=18, easing="ease_out"),
                                Keyframe(at + 24 * tick),
                                Keyframe(stop - 17 * tick, x=-9),
                                Keyframe(stop, x=-30),
                            )
                        ),
                    )
                )
                continue
            # The horizontal boundary shares the shaped line's origin across all letters.
            blur = VariableBlur(
                (
                    (5 * tick, -90 / sx),
                    (13 * tick, 338 / sx),
                    (18 * tick, 440 / sx),
                    (24 * tick, width + 130 / sx),
                ),
                axis="horizontal",
                max_blur=4.0,
                feather=210 / sx,
            )
            # Keep counters and disconnected marks together by grouping overlapping
            # horizontal ink intervals from the shaped line.
            runs: list[tuple[float, float, list[Contour]]] = []
            intervals = []
            for contour in outline.contours:
                coords = [contour.start.x, *(seg[-2] for seg in contour.segments)]
                intervals.append((min(coords), max(coords), contour))
            for left, right, contour in sorted(intervals, key=lambda item: item[0]):
                if runs and left < runs[-1][1]:
                    lo, hi, parts = runs[-1]
                    parts.append(contour)
                    runs[-1] = (lo, max(hi, right), parts)
                else:
                    runs.append((left, right, [contour]))
            for left, _, parts in runs:
                delay = min(12, left * sx * 0.028)
                distance = 67
                motion = Motion(
                    (
                        Keyframe(at, x=26 + distance, skew_x=-0.26),
                        Keyframe(at + (5 + delay) * tick, x=21 + distance, skew_x=-0.26, easing="smooth"),
                        Keyframe(at + (12 + delay) * tick, x=16 - delay * 0.85),
                        Keyframe(at + 30 * tick),
                        Keyframe(stop - 17 * tick, x=-9),
                        Keyframe(stop, x=-30),
                    )
                )
                draws.append(
                    replace(
                        path,
                        shape=VectorPath(tuple(parts)),
                        brush=replace(path.brush, variable_blur=blur),
                        motion=motion,
                        materials=(focus_clip,),
                    )
                )
    return scene.add(Group(tuple(draws), position=origin, scale=Vec2(scale, scale)))


GALLERY = {
    "puzzle-caption": puzzle_caption,
    "scanline-and-glow": scanline_and_glow,
    "gradient-outline-wipe": gradient_outline,
    "ink-dust": ink_dust,
    "mint-unwrite": mint_unwrite,
    "print-register": print_register,
    "oblique-fold": oblique_fold,
    "shape-handoff": shape_handoff,
    "lyric-badge": lyric_badge,
    "sweep-press": sweep_press,
    "lollipop": lollipop,
    "coral-italic": coral_italic,
    "porcelain-mincho": porcelain_mincho,
    "cyber-neon": cyber_neon,
    "sakura-breeze": sakura_breeze,
    "gold-foil": gold_foil,
    "holo-prism": holo_prism,
    "retro-arcade": retro_arcade,
    "winter-frost": winter_frost,
    "frosted-coral": frosted_coral,
}


GUIDE_INK = Color.hex("#64748b")
GUIDE_ACCENT = Color.hex("#38bdf8")
PIVOT_INK = Color.hex("#f59e0b")
LABEL_INK = Color.hex("#cbd5e1")


def add_pivot_marker(scene: Scene, pos: Vec2, start: float, end: float) -> None:
    """Mark a rotation or scale pivot with a subtle crosshair and dot."""
    scene.add(
        PathDraw(
            VectorPath.rectangle(24, 2),
            start,
            end,
            position=pos,
            brush=Brush(color=PIVOT_INK, opacity=0.55),
        ),
        PathDraw(
            VectorPath.rectangle(2, 24),
            start,
            end,
            position=pos,
            brush=Brush(color=PIVOT_INK, opacity=0.55),
        ),
        PathDraw(
            VectorPath.circle(4.5),
            start,
            end,
            position=pos,
            brush=Brush(color=PIVOT_INK, opacity=0.85),
        ),
    )


def add_guide_polyline(
    scene: Scene,
    points: list[Vec2],
    pos: Vec2,
    start: float,
    end: float,
    *,
    color: Color = GUIDE_INK,
    opacity: float = 0.45,
) -> None:
    """Draw a thin ribbon polyline as a motion path reference guide."""
    upper, lower = [], []
    last = len(points) - 1
    for i, pt in enumerate(points):
        a, b = points[max(0, i - 1)], points[min(last, i + 1)]
        length = max(1e-3, hypot(b.x - a.x, b.y - a.y))
        dx, dy = 1.2 * (a.y - b.y) / length, 1.2 * (b.x - a.x) / length
        upper.append(Vec2(pt.x + dx, pt.y + dy))
        lower.append(Vec2(pt.x - dx, pt.y - dy))
    scene.add(
        PathDraw(
            VectorPath.polygon(upper + lower[::-1]),
            start,
            end,
            position=pos,
            brush=Brush(color=color, opacity=opacity),
        )
    )


def cue_icons_showcase() -> Scene:
    """Compare all built-in countdown cue icon shapes side by side."""
    scene = Scene(width=WIDTH, height=HEIGHT, end=4)
    violet = Color.hex("#bdacff")
    icons: tuple[tuple[CueIcon, Color], ...] = (
        ("circle", CYAN), ("star", GOLD), ("sparkle", GOLD),
        ("diamond", CYAN), ("heart", Color.hex("#ff8e9d")), ("petal", PINK),
        ("crescent", violet), ("leaf", Color.hex("#84dbaf")), ("bolt", GOLD),
        ("note8", violet), ("note16", violet), ("notepair", violet),
    )
    for index, (icon, color) in enumerate(icons):
        row, column = divmod(index, 6)
        cx = (column + 0.5) * WIDTH / 6
        top = 16 + row * 116
        scene.add(
            PathDraw(
                Icon(icon, size=60),
                0,
                4,
                position=Vec2(cx - 30, top),
                brush=Brush(color=color),
            ),
            TextDraw(
                icon,
                0,
                4,
                font="DejaVu Sans",
                size=19,
                position=Vec2(cx, top + 81),
                brush=Brush(color=LABEL_INK, opacity=0.9),
            ),
        )
    return scene


def word(text: str = "響く") -> TextDraw:
    return TextDraw(
        text,
        0,
        4,
        font="Noto Sans CJK JP",
        bold=True,
        size=64,
        position=Vec2(WIDTH / 2, HEIGHT / 2),
        brush=Brush(color=CYAN),
    )


def motion_study(effect: str) -> Scene:
    frame = Keyframe
    motions = {
        "pivot-rotation": (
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
    t0 = max(0, keys[0].time - 0.1)
    t1 = min(4, keys[-1].time + 0.15)
    scene = Scene(width=WIDTH, height=HEIGHT, start=t0, end=t1)
    center = Vec2(WIDTH / 2, HEIGHT / 2)
    if effect in {"pivot-rotation", "scale-pulse"}:
        add_pivot_marker(scene, center, t0, t1)
    elif effect == "curve-in":
        pts = [
            Vec2(
                -140 * (1 - i / 24) ** 2,
                50 * (1 - i / 24) ** 2 - 160 * (1 - i / 24) * (i / 24),
            )
            for i in range(25)
        ]
        add_guide_polyline(scene, pts, center, t0, t1, color=GUIDE_ACCENT, opacity=0.45)
    elif effect in {"slide", "shake", "jump", "drift-out", "tween"}:
        scene.add(
            replace(
                word(),
                start=t0,
                end=t1,
                brush=Brush(color=GUIDE_INK, opacity=0.22),
            )
        )
    return scene.add(replace(word(), motion=Motion(keys)))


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
            PathMorph(a, b, 0.4, 2.5, position=center),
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
                PathDraw(shape, 0, 4, position=pos, brush=Brush(color=GUIDE_INK, opacity=0.22)),
                PathDraw(shape, at, 4, position=pos, materials=(MaterialClip(name),)),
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
        add_guide_polyline(
            scene,
            [point(i / 48) for i in range(49)],
            center,
            0,
            scene.end,
            color=GUIDE_ACCENT,
            opacity=0.42,
        )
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
    end = 2.15 if effect == "vector-clip" else 2.55
    scene = Scene(width=WIDTH, height=HEIGHT, end=end)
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
    if effect == "vector-clip":
        scene.add(
            PathDraw(
                VectorPath.circle(83),
                0,
                end,
                position=Vec2(WIDTH / 2, HEIGHT / 2),
                brush=Brush(filled=False, border=2, outline_color=GUIDE_ACCENT, opacity=0.65),
            )
        )
    else:
        scene.add(
            replace(
                word("光る夜空"),
                size=62,
                end=end,
                brush=Brush(color=GUIDE_INK, opacity=0.20),
            )
        )
    return scene.add(
        replace(word("光る夜空"), size=62, materials=(MaterialClip("mask"),), motion=slide)
    )


def band_study(effect: str) -> Scene:
    scene = Scene(width=WIDTH, height=HEIGHT, start=1.2, end=2.85)
    inks = {
        "sweep-brighten": "mix(base, vec3<f32>(1.0), 0.55)",
        "sweep-follow-before": "waiting",
        "sweep-follow-after": "sung",
        "sweep-gradient": "mix(waiting, sung, clamp((ctx.screen.y-75.0)/90.0,0.0,1.0))",
    }
    scene.register_material(
        ShaderPaint(
            "strip",
            f"""
fn shade(ink: vec4<f32>, ctx: KaraPaintContext) -> vec4<f32> {{
    let front = 140.0 + 360.0 * clamp((ctx.time-1.0)/2.0, 0.0, 1.0);
    let waiting = vec3<f32>(0.44,0.35,0.66);
    let sung = vec3<f32>(0.90,0.55,0.18);
    let base = mix(sung,waiting,smoothstep(front-0.5,front+0.5,ctx.screen.x));
    let band = 1.0 - smoothstep(16.0,19.0,abs(ctx.screen.x-front));
    return vec4<f32>(mix(base,{inks[effect]},band),ink.a);
}}""",
        )
    )
    return scene.add(
        replace(
            word("光る夜空"),
            size=68,
            position=Vec2(WIDTH / 2, HEIGHT / 2),
            materials=(MaterialClip("strip"),),
        )
    )


def draw_study(effect: str) -> Scene:
    scene = Scene(width=WIDTH, height=HEIGHT, end=4)
    label = word()
    if effect == "extrusion":
        return scene.add(
            replace(
                label,
                brush=Brush(
                    color=CYAN,
                    extrusion=Extrusion(Vec2(10, 14), PINK, back_color=Color.hex("#643a68")),
                ),
            )
        )
    if effect == "type-scale":
        return scene.add(
            replace(word("響く声"), size=60, scale=Vec2(0.72, 1.42))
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
    if effect == "variable-blur":
        focus = VariableBlur(((0, -70), (1.5, 70), (2.2, 70), (3.2, -70)), max_blur=10, feather=44)
        return Scene(width=WIDTH, height=HEIGHT, end=3.2).add(
            TextDraw("揺らめく旋律", 0, 3.2, Vec2(320, 120), size=86,
                     font="Noto Serif CJK JP", bold=True, brush=Brush(CYAN, variable_blur=focus))
        )
    if effect in {"entry-fold", "word-backplate", "sweep-compress"}:
        scene, base, _ = lettering_sample(None)
        track = replace(base, font="Noto Sans CJK JP", bold=True,
                        highlight=WipeHighlight(color=CYAN))
        if effect == "entry-fold":
            scene.end = .55
            return scene.add(replace(track, transitions=fold_phases(19, track.size)))
        if effect == "word-backplate":
            return add_badges(scene, track)
        return scene.add(replace(track, bindings=(SweepBinding(LyricSpan(), press_on_crossing),)))
    if effect == "type-soft-shadow":
        return soft_shadow_comparison()
    if effect == "replacement-reflow":
        return replacement_reflow()
    if effect == "independent-wipes":
        return independent_wipes()
    if effect == "circumscribe":
        return circumscribe()
    if effect == "contour-highlight":
        return contour_highlight()
    if effect == "lyric-fragments":
        return lyric_fragments()
    if effect == "stipple-wake":
        return stipple_wake()
    if effect == "stipple-dissolve":
        return stipple_dissolve()
    if effect == "stipple-morph":
        return stipple_morph()
    if effect == "stipple-vignette":
        return stipple_vignette()
    if effect == "same-row-morph":
        return same_row_morph()
    if effect in {"matching-shapes", "matching-shapes-morph"}:
        return matching_shapes(transform_mismatches=effect == "matching-shapes-morph")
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
        "pivot-rotation",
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
    if effect == "shader-paint":
        scene = ribbon_scene("光る夜空", "Noto Sans CJK JP")
        scene.start, scene.end = 1.4, 2.6
        return scene
    if effect == "shader-motion":
        return moving_gradient("光る夜空")
    cue = effect.removesuffix("-cue") if effect.endswith("-cue") else ""
    if effect == "cue-icons":
        return cue_icons_showcase()
    if effect == "sweep-ruby":
        base = replace(
            sample_track(sample_line(("歌声|うたごえ", 1.15), ("を", 0.25), ("響|ひび", 0.60))),
            size=58,
            bold=True,
        )
    elif effect.startswith("sweep-"):
        base = replace(sample_track(sample_line(("光る夜空", 2.0))), size=66, bold=True)
    elif cue or effect == "cue-wipe-stepped":
        base = replace(sample_track(sample_line(("星の声", 2.0))), size=46, bold=True)
    elif effect.startswith(("entry-", "exit-")):
        base = replace(
            sample_track(
                sample_line(("星", 0.35), ("の", 0.20), ("声", 0.45), ("が", 0.25), ("響", 0.45), ("く", 0.30))
            ),
            size=58,
            bold=True,
        )
        if effect in {"entry-write", "exit-unwrite"}:
            base = replace(
                base,
                source=(sample_line(("星|ほし", 0.55), ("の", 0.35), ("声|こえ", 1.1)),),
                size=72,
            )
    else:
        base = replace(
            sample_track(
                sample_line(("夜", 0.30), ("空", 0.35), ("に", 0.20), ("響", 0.50), ("く", 0.65))
            ),
            size=58,
            bold=True,
        )
    track = base
    band = Scanline(color=GOLD, width=16, softness=5)
    if effect == "karaoke-rows":
        scene.start, scene.end = 0.5, 2.95
        lines = (
            sample_line(("星を", 0.45), ("追う", 0.60), start=0.6),
            sample_line(("光の中へ", 1.05), start=1.7, line_id="reply"),
        )
        return scene.add(
            replace(sample_track(*lines), rows=2, size=44, bold=True)
        )
    if effect.startswith("cue-icon-"):
        icon = cast(CueIcon, effect.removeprefix("cue-icon-"))
        return scene.add(
            PathDraw(Icon(icon, size=100), 0, 4, position=Vec2(270, 70), brush=Brush(CYAN))
        )
    if effect == "lyric-echo":
        scene.end = 3.5
        echo_text = "光る夜空"
        echo_base = replace(
            sample_track(
                sample_line(("光", 0.32), ("る", 0.32), ("夜", 0.46), ("空", 0.90))
            ),
            size=58,
            bold=True,
        )
        scene.add(echo_base)
        [row] = scene.layout(include_syllables=True).tracks[0].lines
        for syllable in row.syllables:
            a, b = syllable.timing
            scene.add(
                TextDraw(
                    echo_text[syllable.index],
                    a,
                    b + 0.25,
                    font="Noto Sans CJK JP",
                    bold=True,
                    size=echo_base.size,
                    position=syllable.bounds.center,
                    brush=Brush(color=PINK, opacity=0.62),
                    motion=Motion((Keyframe(a), Keyframe(b + 0.25, y=-34, opacity=0))),
                )
            )
        return scene
    if effect == "lyric-highlights":
        hl_base = replace(
            sample_track(
                sample_line(("夜", 0.32), ("空", 0.38), ("の", 0.28), ("星", 0.82))
            ),
            size=60,
            bold=True,
        )
        line = next(iter(cast(tuple[LyricSource, ...], hl_base.source)))
        return scene.add(
            replace(
                hl_base,
                effects=(
                    LyricEffect(LyricSpan.text(line.id, "空"), sung_fill=PINK),
                    LyricEffect(LyricSpan.text(line.id, "星"), sung_fill=GOLD),
                ),
            )
        )
    if effect == "stroke-flash":
        return scene.add(
            replace(
                base,
                border=4.0,
                outline_color=Color.hex("#334155"),
                stroke_flash=True,
            )
        )
    if effect == "vector-guide":
        triangle = VectorPath.polygon([(0.08, -0.72), (0.63, -0.38), (0.08, -0.04)])
        return scene.add(replace(
            base,
            source=(sample_line(("◆", 0.45), ("星の声", 1.55)),),
            symbols={"◆": LyricSymbol(triangle, advance=0.78)},
        ))
    if effect in {"sweep-front-tint", "soft-front"}:
        return scene.add(
            replace(
                sample_track(sample_line(("光る夜空", 2.0))),
                size=66,
                bold=True,
                highlight=WipeHighlight(
                    color=CYAN,
                    feather=22,
                    front_color=GOLD,
                ),
            )
        )
    if cue or effect == "cue-wipe-stepped":
        scene.start, scene.end = 0.1, 1.33
    if effect == "cue-wipe-stepped":
        return scene.add(
            replace(
                base,
                source=(sample_line(("星の声", 2.0)),),
                cues={"wipe": WipeCue(progress="stepped", step_duration_hint=1 / 3)},
                line_cues={"line": (LyricCue("count", "wipe", placement="inline"),)},
            )
        )
    if effect in {"sparkle", "petal"}:
        return scene.add(
            replace(
                base,
                particles=ParticlePreset("twinkle" if effect == "sparkle" else "petal", rate=12, seed=4),
            )
        )
    if effect in {"default-recipe", "duotone", "karaoke-theme"}:
        return scene.add(
            replace(
                base,
                border=3.8 if effect == "duotone" else base.border,
                outline_color=Color.hex("#334155") if effect == "duotone" else base.outline_color,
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
    if effect.startswith("post-"):
        name = effect.removeprefix("post-")
        immediate = name == "unwrite-now"
        kind = cast(TransitionKind, "unwrite" if immediate else name.replace("-", "_"))
        line = sample_line(
            ("夜|よ", .38), ("空|ぞら", .21), ("に", .17), ("響|ひび", .80),
            ("く", .18), ("光|ひかり", .34), ("の", .23), ("中|なか", .62),
            start=.55,
        )
        scene.start, scene.end = .45, line.end + (.60 if immediate else .78)
        return scene.add(replace(
            sample_track(line), size=54, ruby_size=21, bold=True, tail=0,
            highlight=WipeHighlight(color=GOLD, feather=3),
            transitions=TransitionPreset(
                enter="none", exit=kind, exit_duration=.60,
                exit_timing=PostSweep(lag=0 if immediate else 1),
            ),
        ))
    if effect == "dry-ink":
        pink = Color.hex("#ffc4d4")
        ivory = Color.hex("#fff3ed")
        return scene.add(replace(
            base, font="Noto Serif CJK JP", size=110, border=0, blur=0.85,
            color=Color.hex("#928aa2"),
            after_gradient=Gradient(((0, pink), (1, ivory))),
            highlight=WipeHighlight(color=pink, feather=5),
            effects=(LyricEffect(LyricSpan(), material=scene.dry_ink(), clock="display"),),
        ))
    if effect == "entry-radial-flare":
        scene.start, scene.end = 0.15, 1.85
        ink = Color.hex("#4b210a")
        flare = scene.radial_flare(radius=185)
        return scene.add(replace(
            base,
            font="Noto Serif CJK JP",
            color=ink,
            outline_color=ink,
            border=1.1,
            glow=Glow(WHITE, border=7, blur=5, opacity=1),
            highlight=None,
            effects=(LyricEffect(LyricSpan(), material=flare, clock="display"),),
        ))
    if effect.startswith(("entry-", "exit-")):
        side, name = effect.split("-", 1)
        if side == "entry":
            scene.start, scene.end = {
                "none": (0, 0.45),
                "four-way-in": (0.18, 1.65),
                "glow-in": (0.1, 0.65),
                "fade": (0.1, 0.85),
                "note": (0.1, 1.5),
                "petal": (0.1, 1.5),
                "write": (0.12, 1.45),
            }.get(name, (0.1, 1.15))
            if name == "four-way-in":
                base = replace(
                    sample_track(
                        sample_line(("夜空|よぞら", 0.42), ("を", 0.18), ("越|こ", 0.38), ("えて", 1.02))
                    ),
                    size=50,
                )
            if name in {"note", "petal"}:
                # Let the last particles settle without starting a colour wipe.
                base = replace(base, highlight=WipeHighlight(color=base.color))
        else:
            scene.start, scene.end = 3.15, 3.95
            if name == "glow-out":
                scene.end = 3.7
            elif name == "unwrite":
                scene.start, scene.end = 3.1, 4.4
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
            base = replace(base, particles=ParticlePreset(seed=4))
        kind = four_way_in() if name == "four-way-in" else cast(TransitionKind, name.replace("-", "_"))
        track = replace(
            base,
            transitions=TransitionPreset(
                enter=kind if side == "entry" else "none",
                exit=kind if side == "exit" else "none",
                enter_duration=1.0 if name == "write" else 0.65,
                exit_duration=1.0 if name == "unwrite" else 0.65,
            ),
        )
    elif cue:
        factory = {"signal": SignalCue, "wipe": WipeCue, "text": TextCue, "bars": BarsCue, "volume": VolumeCue}[cue]
        track = replace(base, cues={cue: factory(step_duration_hint=1 / 3)},
                        line_cues={"line": (LyricCue("count", cue, placement="inline"),)})
    elif effect == "glow":
        track = replace(
            base,
            glow=Glow(PINK, border=3, blur=6),
            after_glow=Glow(CYAN, border=3, blur=6),
            highlight=WipeHighlight(color=CYAN, feather=8, scanline=band),
        )
    elif effect.startswith("decoration-"):
        kind = cast(ParticleKind, effect.removeprefix("decoration-").replace("-", "_"))
        track = replace(base, particles=ParticlePreset(kind, seed=4))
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
        type_base = replace(
            sample_track(sample_line(("星の響き", 2.0))),
            size=64,
            bold=False,
        )
        variants = {
            "family": replace(type_base, font="Noto Serif CJK JP", size=66),
            "size": replace(type_base, source=(sample_line(("響く", 2.0)),), size=92, bold=True),
            "bold": replace(type_base, bold=True, size=68),
            "italic": replace(
                type_base,
                source=(sample_line(("風を追う", 2.0)),),
                italic=True,
                bold=True,
                size=66,
            ),
            "spacing": replace(
                type_base,
                source=(sample_line(("星の声", 2.0)),),
                spacing=30,
                size=56,
            ),
            "border": replace(
                type_base,
                bold=True,
                border=7.0,
                outline_color=Color.hex("#0f172a"),
            ),
            "blur": replace(type_base, bold=True, blur=4.5, color=CYAN),
            "shadow": replace(
                type_base,
                bold=True,
                shadow=Vec2(8, 8),
                shadow_color=Color.hex("#000000d8"),
            ),
        }
        track = variants[effect.removeprefix("type-")]
    elif effect != "highlight-none":
        raise ValueError(effect)
    return scene.add(track)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("effect")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.effect).export(args.output)
