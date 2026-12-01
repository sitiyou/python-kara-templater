"""Behavioral tests for ASS parsing, structured LyricSource, SourceFilter, and window inference."""

from pathlib import Path
from typing import cast

import kara_templater as kt
from kara_templater import (
    Color,
    Document,
    LyricSegment,
    LyricSource,
    LyricUnit,
    Scene,
    SourceFilter,
    Track,
    WipeHighlight,
    layout_tracks,
)

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def test_ass_export_is_completely_removed():
    for removed in ("export_ass", "export_ass_file", "AssDialogue", "AssResult"):
        assert not hasattr(kt, removed)
        assert removed not in kt.__all__


def test_parse_and_load_ass_document():
    doc = Document.load(EXAMPLES / "karaoke.ass")
    assert doc.width > 0 and doc.height > 0
    assert len(doc.styles) >= 1
    assert len(doc.events) >= 1
    assert doc.raw_ass.strip().startswith("[Script Info]")


def test_structured_lyric_sources_compile_without_ass():
    lines = [
        LyricSource(
            id="line-1",
            start=0.5,
            end=2.5,
            text="星空",
            units=(
                LyricUnit(start=0, end=1, segments=(LyricSegment(0.5, 1.5, reading="ほし"),)),
                LyricUnit(start=1, end=2, segments=(LyricSegment(1.5, 2.5, reading="ぞら"),)),
            ),
        )
    ]
    doc = Document.from_lyrics(lines, width=1280, height=720, bpm=120.0)
    track = Track(
        source=doc,
        font="sans-serif",
        size=48.0,
        highlight=WipeHighlight(color=Color.hex("#38bdf8"), reading_units=True),
    )
    layout = layout_tracks([track])
    tracks = cast(list[dict[str, object]], layout["tracks"])
    assert len(tracks) == 1
    assert len(cast(list[object], tracks[0]["lines"])) == 1
    hook = Scene(width=1280, height=720).add(track).compile_hook()
    assert b"//!HOOK MAIN" in hook


def test_source_filter_selects_subset_of_events():
    ass = """[Script Info]
ScriptType: v4.00+
PlayResX: 1280
PlayResY: 720

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Lead,sans-serif,48,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,2,0,2,20,20,20,1
Style: Chorus,sans-serif,48,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,2,0,2,20,20,20,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.50,0:00:02.00,Lead,,0,0,0,,{\\k50}One {\\k50}two
Dialogue: 0,0:00:03.00,0:00:04.50,Chorus,,0,0,0,,{\\k50}Three {\\k50}four
"""
    full_layout = layout_tracks([Track(source=ass, font="sans-serif")])
    filtered_layout = layout_tracks(
        [Track(source=ass, font="sans-serif", select=SourceFilter(styles=("Lead",)))]
    )
    full_lines = cast(list[object], cast(list[dict[str, object]], full_layout["tracks"])[0]["lines"])
    filt_lines = cast(list[object], cast(list[dict[str, object]], filtered_layout["tracks"])[0]["lines"])
    assert len(full_lines) == 2
    assert len(filt_lines) == 1


def test_raw_ass_string_source_infers_scene_end_beyond_10_seconds(tmp_path: Path):
    doc = Document.load(EXAMPLES / "karaoke.ass")
    late_ass = doc.raw_ass
    for digit in range(9, -1, -1):
        late_ass = late_ass.replace(f"0:00:0{digit}.", f"0:00:{20 + digit}.")
    scene = Scene(width=doc.width, height=doc.height).add(
        Track(source=late_ass, font="sans-serif")
    )
    assert "end" not in scene.to_portable()
    res_dir = scene.export_resources(tmp_path / "late_res")
    import json

    meta = json.loads((res_dir / "textures.json").read_text(encoding="ascii"))
    time_info = meta["time"]
    assert time_info["end"] > 20.0, f"expected inferred end > 20s for late raw ASS string, got {time_info}"
