"""Behavioral tests for ASS parsing, structured LyricSource, SourceFilter, and window inference."""

from pathlib import Path

import pytest

import kara_templater as kt
from kara_templater import (
    BarsCue,
    ChapterCue,
    Color,
    Document,
    LyricSegment,
    LyricSource,
    LyricUnit,
    Scene,
    SourceFilter,
    Track,
    WipeHighlight,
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


def test_ass_count_in_comments_do_not_bind_or_suppress_track_cues():
    source = (EXAMPLES / "karaoke.ass").read_text(encoding="utf-8")
    marked = source.replace(r"{\k", r'{kara:v1 cue id="" preset=unknown}{\k', 1)
    assert marked != source
    cue = ChapterCue(BarsCue(steps=1, step_duration_hint=.1))
    document = Document.parse(source)
    clean = Scene(width=document.width, height=document.height).add(Track(document, chapter_cue=cue))
    legacy = Scene(width=document.width, height=document.height).add(Track(Document.parse(marked), chapter_cue=cue))
    assert clean.layout().tracks[0].lines[0].count_ins
    assert clean.compile_hook() == legacy.compile_hook()


def test_ass_dimensions_use_parser_values_and_reject_invalid_sizes():
    default_size = Document.parse("[Script Info]\n")
    assert (default_size.width, default_size.height) == (384, 288)
    with pytest.raises(ValueError, match="ASS script dimensions"):
        Document.parse("[Script Info]\nPlayResX: -1280\nPlayResY: 720\n")


def test_chapter_starts_follow_source_order_and_keep_lyric_timing():
    notes = (LyricUnit(0, 1, (LyricSegment(1.137, 1.654, "ほし"),)),)
    lines = [
        LyricSource("intro", 1.137, 1.654, "星", notes, chapter="original", midi_channel=2),
        LyricSource("first", 2, 3, "声", ()),
        LyricSource("next", 4, 5, "風", (), chapter="old-break"),
        LyricSource("last", 6, 7, "雪", ()),
    ]
    source = Document.from_lyrics(lines, width=1280, height=720, bpm=120, channel_colors={2: Color.hex("ABCDEF")})
    song = source.with_chapter_starts({"last": "coda", "first": "verse"})
    assert tuple(line.chapter for line in song.lyric_sources) == ("original", "verse", "verse", "coda")
    assert source.lyric_sources == tuple(lines)
    assert song.lyric_sources[0] == lines[0]
    assert song.lyric_sources[2].start == lines[2].start
    assert (song.width, song.height, song.bpm, song.channel_colors) == (1280, 720, 120, source.channel_colors)
    with pytest.raises(ValueError, match="unknown chapter start line IDs: removed"):
        source.with_chapter_starts({"removed": "verse"})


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
        highlight=WipeHighlight(color=Color.hex("#38bdf8"), pacing="readings"),
    )
    scene = Scene(width=1280, height=720).add(track)
    layout = scene.layout()
    tracks = layout.tracks
    assert len(tracks) == 1
    assert len(tracks[0].lines) == 1
    hook = scene.compile_hook()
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
    full_layout = Scene(width=1280, height=720).add(Track(source=ass, font="sans-serif")).layout()
    filtered_layout = Scene(width=1280, height=720).add(
        Track(source=ass, font="sans-serif", select=SourceFilter(styles=("Lead",))),
    ).layout()
    full_lines = full_layout.tracks[0].lines
    filt_lines = filtered_layout.tracks[0].lines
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
