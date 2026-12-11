"""Render the README showcase over a dark background at 960 × 360 and 24 fps.

Run ``python -m examples.readme_showcase`` to export ``build/readme-showcase.hook``.
Render 111 frames over solid #151D2C, including three frames after the fade.
For the README loop, start at frame 53 and encode as WebP at quality 84.
Encode the fade-out and the start of the next entrance as independent frames.
"""

from __future__ import annotations

from pathlib import Path

from kara_templater import (
    Brush,
    Color,
    CuePath,
    Document,
    Glow,
    Gradient,
    Keyframe,
    LyricCue,
    LyricEffect,
    LyricSegment,
    LyricSource,
    LyricSpan,
    LyricUnit,
    MaterialClip,
    Motion,
    PaintInput,
    ParticlePreset,
    PathDraw,
    Rect,
    ScalePulse,
    Scanline,
    Scene,
    SecondaryOutline,
    ShaderPaint,
    SignalCue,
    TextDraw,
    Track,
    TransitionPreset,
    Vec2,
    VectorPath,
    WipeHighlight,
    fade_in_out,
)

# Custom WGSL material: iridescent champagne-gold -> cyan-violet foil,
# subtle horizontal scanlines, and a moving diagonal specular glint.
PRISMATIC_FOIL_WGSL = """
fn shade(
    material: vec4<f32>,
    ctx: KaraPaintContext,
    sheen_tint: vec3<f32>,
    sheen_strength: f32,
) -> vec4<f32> {
    let phase = ctx.screen.x * 0.0085 - ctx.time * 1.45 + ctx.local.y * 0.012;
    let irid = vec3<f32>(
        0.96 - 0.13 * sin(phase),
        0.84 + 0.09 * cos(phase * 0.8),
        0.62 + 0.34 * (0.5 + 0.5 * sin(phase - 0.8)),
    );
    let diag = fract(ctx.screen.x * 0.0014 + ctx.local.y * 0.0022 - ctx.time * 0.36);
    let distance = (diag - 0.5) * 9.5;
    let glint = exp(-distance * distance) * sheen_strength;
    let scan = 0.94 + 0.06 * sin(ctx.screen.y * 1.4 + ctx.time * 5.0);

    let base = mix(material.rgb, irid, 0.72);
    let lit = clamp((base + sheen_tint * glint) * scan, vec3<f32>(0.0), vec3<f32>(1.0));
    return vec4<f32>(lit, material.a);
}
"""

SUBTITLE_TEXT = "A melody resounding across the night sky"


def sample_document(width: int = 960, height: int = 360) -> Document:
    """Create the default Japanese demo line with per-unit ruby furigana."""
    line = LyricSource(
        "showcase-1",
        0.75,
        3.55,
        "夜空に響く旋律",
        (
            LyricUnit(0, 2, (LyricSegment(0.75, 1.45, "よぞら"),)),
            LyricUnit(2, 3, (LyricSegment(1.45, 1.75),)),
            LyricUnit(3, 4, (LyricSegment(1.75, 2.25, "ひび"),)),
            LyricUnit(4, 5, (LyricSegment(2.25, 2.52),)),
            LyricUnit(5, 7, (LyricSegment(2.52, 3.55, "せんりつ"),)),
        ),
    )
    return Document.from_lyrics([line], width=width, height=height)


def build(
    document: Document,
    *,
    subtitle: str | None = SUBTITLE_TEXT,
    add_ribbon: bool = True,
) -> Scene:
    """Build the full README showcase scene from a timed Document."""
    scene = Scene(width=document.width, height=document.height, fps=24)

    # Register custom WGSL shader and vector paths (countdown diamond + 4-point ribbon star).
    scene.register_material(
        ShaderPaint(name="prismatic_foil", wgsl=PRISMATIC_FOIL_WGSL)
    )
    scene.register_path(
        "cue_diamond",
        VectorPath.polygon(((0.0, -1.0), (1.0, 0.0), (0.0, 1.0), (-1.0, 0.0))),
    )
    scene.register_path("ribbon_star", VectorPath.star(4, 10.0, 2.8))

    lead = Track(
        source=document,
        id="lead",
        font="Noto Serif CJK JP",
        ruby_font="Noto Sans CJK JP",
        size=88.0,
        ruby_size=24.0,
        bold=True,
        ruby_bold=True,
        border=3.5,
        ruby_border=2.0,
        rows=1,
        anchor="center",
        align="center",
        region=Rect(64.0, 0.0, document.width - 128.0, document.height),
        preview=0.70,
        tail=0.95,
        color=Color.hex("#D4DEF0").with_alpha(160),
        ruby_color=Color.hex("#C3D2EB").with_alpha(175),
        outline_color=Color.hex("#101626"),
        shadow=Vec2(0.0, 3.5),
        shadow_color=Color.hex("#060810").with_alpha(190),
        secondary_outline=SecondaryOutline(
            width=2.0, color=Color.hex("#88DCFF").with_alpha(70)
        ),
        highlight=WipeHighlight(
            color=Color.hex("#FFE2A4"),
            ruby_color=Color.hex("#FFF0C8"),
            feather=24.0,
            ruby_feather=12.0,
            pulse=ScalePulse(peak=1.08, peak_at=0.35),
            scanline=Scanline(
                color=Color.hex("#FFF7DC"),
                width=12.0,
                softness=22.0,
                strength=0.85,
            ),
        ),
        after_gradient=Gradient(
            stops=(
                (0.0, Color.hex("#F8D494")),
                (0.55, Color.hex("#F5B8E0")),
                (1.0, Color.hex("#9BE2FF")),
            ),
            axis="horizontal",
        ),
        after_glow=Glow(
            color=Color.hex("#A9DCFF"),
            border=5.0,
            blur=14.0,
            opacity=0.72,
        ),
        transitions=TransitionPreset(
            enter="rise",
            exit="fade",
            enter_duration=0.45,
            exit_duration=0.45,
            stagger=0.4,
        ),
        cues={
            "lead": SignalCue(
                steps=3,
                step_duration_hint=0.22,
                shape=CuePath("cue_diamond"),
                size=14.0,
                spacing=24.0,
                line_edge="above",
                before=Color.hex("#FFE098"),
                after=Color.hex("#A0B9E1"),
                outline_color=Color.hex("#101626"),
            ),
        },
        line_cues={
            line.id: (LyricCue("count-in", "lead"),) for line in document.lyric_sources
        },
        particles=ParticlePreset(
            kind="twinkle",
            size=0.28,
            rate=14.0,
            seed=2026,
            colors=(
                Color.hex("#FFEAA8"),
                Color.hex("#FFD280"),
                Color.hex("#88E4FF"),
                Color.hex("#DAC2FF"),
                Color.hex("#FFFDF0"),
            ),
        ),
        effects=(
            LyricEffect(
                span=LyricSpan(),
                clock="display",
                material=MaterialClip(
                    program="prismatic_foil",
                    target="fill",
                    wipe_mix=0.0,
                    arguments=(
                        PaintInput("sheen_tint", Color.hex("#FFF8E8")),
                        PaintInput("sheen_strength", 0.42),
                    ),
                ),
            ),
        ),
    )
    scene.add(lead)

    # Measure laid-out lines to attach the starlight progress ribbon and translation track.
    if add_ribbon or subtitle:
        for track_layout in scene.layout().tracks:
            for line in track_layout.lines:
                disp_start, disp_end = line.display
                sing_start, sing_end = line.timing
                ribbon_y = line.bounds.y + line.bounds.height + 26.0
                ribbon_w = max(120.0, line.bounds.width)
                ribbon_left = line.bounds.x

                if add_ribbon:
                    bar_shape = VectorPath.rectangle(ribbon_w, 2.0, centered=False)
                    # Hairline base track
                    scene.add(
                        PathDraw(
                            shape=bar_shape,
                            start=disp_start,
                            end=disp_end,
                            position=Vec2(ribbon_left, ribbon_y),
                            brush=Brush(color=Color.hex("#B4C8EB").with_alpha(72)),
                            motion=fade_in_out(
                                disp_start, disp_end, fade_in=0.35, fade_out=0.35
                            ),
                        )
                    )
                    # Animated gold fill ribbon synced to the line's singing window
                    scene.add(
                        PathDraw(
                            shape=bar_shape,
                            start=sing_start,
                            end=disp_end,
                            position=Vec2(ribbon_left, ribbon_y),
                            brush=Brush(
                                color=Color.hex("#FFDC94").with_alpha(220), blur=1.5
                            ),
                            motion=Motion(
                                (
                                    Keyframe(sing_start, scale_x=0.001),
                                    Keyframe(sing_end),
                                    Keyframe(
                                        max(sing_end, disp_end - 0.35), easing="smooth"
                                    ),
                                    Keyframe(disp_end, opacity=0.0),
                                )
                            ),
                        )
                    )
                    star_end = min(disp_end, sing_end + 0.30)
                    star_fade_in = min(0.12, (sing_end - sing_start) / 2)
                    if star_fade_in > 0:
                        scene.add(
                            PathDraw(
                                shape="ribbon_star",
                                start=sing_start,
                                end=star_end,
                                position=Vec2(ribbon_left, ribbon_y + 1.0),
                                brush=Brush(color=Color.hex("#FFF4D2"), blur=2.5),
                                motion=Motion(
                                    (
                                        Keyframe(sing_start, opacity=0.0),
                                        Keyframe(
                                            sing_start + star_fade_in,
                                            x=ribbon_w
                                            * star_fade_in
                                            / (sing_end - sing_start),
                                        ),
                                        Keyframe(sing_end, x=ribbon_w, easing="smooth"),
                                        Keyframe(star_end, x=ribbon_w, opacity=0.0),
                                    )
                                ),
                            ),
                        )

                if subtitle:
                    scene.add(
                        TextDraw(
                            text=subtitle,
                            start=disp_start,
                            end=disp_end,
                            position=Vec2(
                                line.bounds.x + line.bounds.width * 0.5, ribbon_y + 30.0
                            ),
                            size=24.0,
                            font="Noto Sans CJK JP",
                            alignment=5,
                            brush=Brush(
                                color=Color.hex("#CEDAEF").with_alpha(210),
                                outline_color=Color.hex("#080B14").with_alpha(200),
                                border=2.0,
                            ),
                            motion=fade_in_out(
                                disp_start, disp_end, fade_in=0.45, fade_out=0.40
                            ),
                        )
                    )

    return scene


if __name__ == "__main__":
    build(sample_document()).export(Path("build/readme-showcase.hook"))
