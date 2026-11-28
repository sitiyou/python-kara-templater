"""Sweep a blue vertical gradient from the outline into the face of each glyph."""

import argparse
from pathlib import Path

from kara_templater import (
    BLACK,
    WHITE,
    Color,
    Document,
    Line,
    LyricGradient,
    LyricHighlights,
    LyricScene,
    SecondaryOutline,
    StatePatch,
    Style,
    Track,
    build_lyric_scene,
)


def build() -> LyricScene:
    doc = Document.create(
        width=1280, height=720,
        styles=(Style(fontname="Noto Serif CJK JP Black", fontsize=96, outline=4, shadow=5),),
    )
    doc.records.extend((
        Line(start_time=550, end_time=3000, text=r"{\k60}星|ほし{\k35}の{\k100}庭|にわ{\k50}へ"),
        Line(start_time=3000, end_time=5300, text=r"{\k95}光|ひかり{\k35}を{\k65}追|お{\k35}う"),
    ))
    wipe = LyricHighlights.from_timing(
        StatePatch(outline=Color.hex("#202024")),
        base_paint=StatePatch(fill=WHITE),
        base_material=LyricGradient(
            (Color.hex("#2114EF"), Color.hex("#37A8F4")), positions=(0.18, 0.86), channel="outline",
        ),
        material=LyricGradient((Color.hex("#385AFF"), Color.hex("#39CCFA")), positions=(0.18, 0.63)),
        secondary_outline=SecondaryOutline(BLACK, 2.5),
        after_secondary_outline=SecondaryOutline(WHITE, 2.5),
    )
    return build_lyric_scene(doc, tracks=(Track(id="lead", effects=(wipe,)),))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    build().export(parser.parse_args().output)
