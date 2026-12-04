"""One row of alternating motion, one accented occurrence, and a word-bound ornament."""

from pathlib import Path

from kara_templater import (
    Brush,
    Color,
    Group,
    LyricAnchor,
    LyricEffect,
    LyricSegment,
    LyricSource,
    LyricSpan,
    LyricUnit,
    PathDraw,
    PhaseMotion,
    Scene,
    Slide,
    Track,
    TransitionPreset,
    Vec2,
    VectorPath,
    WipeHighlight,
)


def build() -> Scene:
    line = LyricSource(
        "refrain",
        1,
        3,
        "星と星",
        (
            LyricUnit(0, 1, (LyricSegment(1, 1.6, "ほし"),)),
            LyricUnit(1, 2, (LyricSegment(1.6, 2),)),
            LyricUnit(2, 3, (LyricSegment(2, 3, "ほし"),)),
        ),
    )
    last_star = LyricSpan.text("refrain", "星", occurrence=2)
    alternating = PhaseMotion((Slide(Vec2(0, -0.65)), Slide(Vec2(0, 0.65))))
    track = Track(
        (line,),
        font="Noto Sans CJK JP",
        size=64,
        rows=1,
        preview=0.8,
        tail=0.5,
        transitions=TransitionPreset(
            enter="fade", enter_by_line={"refrain": alternating}, enter_duration=0.8
        ),
        highlight=WipeHighlight(Color.hex("#FFD782")),
        effects=(LyricEffect(last_star, sung_outline=Color.hex("#C25392")),),
    )
    dot = PathDraw(
        VectorPath.rectangle(6, 6),
        0.2,
        3.5,
        position=Vec2(0, 45),
        brush=Brush(Color.hex("#FFD782")),
    )
    return Scene(width=640, height=360, end=3.5, fps=60).add(
        track, Group((dot,), anchor=LyricAnchor(last_star))
    )


if __name__ == "__main__":
    build().export(Path("build/phrase-overrides.hook"))
