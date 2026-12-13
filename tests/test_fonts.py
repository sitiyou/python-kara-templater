"""Behavioral tests for pure-Rust fontdb resolution, WOFF1, FONTCONFIG isolation, and zero C font libs."""

import io
import os
import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import escape

import pytest

from kara_templater import (
    Document,
    FontSource,
    FontSpec,
    Group,
    LyricSegment,
    LyricSource,
    LyricSpan,
    LyricUnit,
    Scene,
    TextDraw,
    Track,
    Vec2,
    VectorPath,
    compile_hook,
    load_font,
    resolve_font,
)

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
FONTS = Path(__file__).resolve().parent / "fonts"


def _sfnt_to_woff1(sfnt: bytes) -> bytes:
    from fontTools.ttLib import TTFont

    font = TTFont(io.BytesIO(sfnt))
    font.flavor = "woff"
    buf = io.BytesIO()
    font.save(buf)
    return buf.getvalue()


def test_desktop_auto_resolves_named_font_for_track_and_text():
    doc = Document.load(EXAMPLES / "karaoke.ass")
    scene = Scene(width=doc.width, height=doc.height).add(
        Track(source=doc, font=FontSpec("sans-serif", bold=True), size=48.0),
        TextDraw(text="Title", start=0.0, end=1.5, position=Vec2(640.0, 120.0), font="sans-serif"),
    )
    hook = scene.compile_hook()
    assert b"//!HOOK MAIN" in hook


def test_load_font_accepts_ttf_and_woff1_and_prioritizes_registered_face():
    ttf_bytes = (FONTS / "KaraTestPrimary.ttf").read_bytes()
    family_ttf = load_font(ttf_bytes)
    assert family_ttf == "Kara Test Primary"

    woff_bytes = _sfnt_to_woff1(ttf_bytes)
    family_woff = load_font(woff_bytes)
    assert family_woff == "Kara Test Primary"

    info = resolve_font("Kara Test Primary")
    assert info["match"] == "family"
    assert resolve_font("KaraTestPrimary-Regular")["match"] == "alias"
    assert info["registered"] is True
    assert info["family"] == "Kara Test Primary"


def test_explicit_font_source_stack_works():
    src = FontSource.load(FONTS / "DejaVuSans.ttf")
    doc = Document.load(EXAMPLES / "karaoke.ass")
    scene = Scene(width=doc.width, height=doc.height).add(
        Track(source=doc, size=48.0, fonts=(0,)),
    )
    hook = scene.compile_hook(fonts=[src])
    assert b"//!HOOK MAIN" in hook


def test_em_geometry_is_independent_of_windows_metrics_and_face_units():
    from fontTools.ttLib import TTFont
    from fontTools.ttLib.scaleUpem import scale_upem

    primary = FontSource.load(FONTS / "KaraTestPrimary.ttf")  # Only covers A and space.
    original = FontSource.load(FONTS / "DejaVuSans.ttf")
    line = LyricSource("ab", 0, 1, "AH", (LyricUnit(0, 2, (LyricSegment(0, 1, "HA"),)),))
    track = Track(source=(line,), fonts=(0, 1), size=50, ruby_size=25, border=0)
    scene = Scene().add(track)
    expected = scene.layout(fonts=[primary, original])
    hook = scene.compile_hook(fonts=[primary, original])
    path = VectorPath.from_text("H", original, size=50)

    for factor in (1, 2):
        with TTFont(io.BytesIO(original.data)) as font:
            scale_upem(font, 2048 * factor)  # DejaVu Sans design units per em.
            font["OS/2"].usWinAscent += 1200  # ty: ignore[missing-attribute]
            output = io.BytesIO()
            font.save(output)
        changed = FontSource(output.getvalue())
        assert scene.layout(fonts=[primary, changed]) == expected
        assert scene.compile_hook(fonts=[primary, changed]) == hook
        assert VectorPath.from_text("H", changed, size=50) == path


def test_cff_palt_keeps_pen_offsets_when_a_closed_outline_has_no_bbox():
    from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
    from fontTools.fontBuilder import FontBuilder
    from fontTools.misc.psCharStrings import T2CharString

    font = FontBuilder(1000, isTTF=False)
    glyphs = [".notdef", "space", "ko", "no"]
    font.setupGlyphOrder(glyphs)
    font.setupCharacterMap({32: "space", ord("こ"): "ko", ord("の"): "no"})
    font.setupHorizontalMetrics(dict.fromkeys(glyphs, (1000, 250)))
    font.setupHorizontalHeader(ascent=850, descent=-150)
    font.setupNameTable({"familyName": "Kara Test CFF", "styleName": "Regular"})
    font.setupOS2()
    font.setupPost()

    # The second endchar makes ttf-parser reject the bounding box after
    # delivering the same closed outline as the ordinary charstring.
    square = [250, 0, "rmoveto", 500, 0, 0, 500, -500, 0, "rlineto", "endchar"]
    font.setupCFF(
        "KaraTestCFF",
        {},
        {
            ".notdef": T2CharString(program=["endchar"]),
            "space": T2CharString(program=["endchar"]),
            "ko": T2CharString(program=[*square, "endchar"]),
            "no": T2CharString(program=square),
        },
        {},
    )
    addOpenTypeFeaturesFromString(
        font.font,
        "feature palt { pos ko <-220 0 -440 0>; pos no <-120 0 -240 0>; "
        "pos space <-100 0 -200 0>; } palt;",
    )
    data = io.BytesIO()
    font.save(data)
    line = LyricSource("line", 0, 1, "この こ", (LyricUnit(0, 4, (LyricSegment(0, 1),)),))
    track = Track((line,), size=100, fonts=(0,), palt=True, border=0)
    cells = Scene().add(track).measure(
        track, {"all": LyricSpan(line="line")}, fonts=[FontSource(data.getvalue())]
    )["all"].body
    assert [cell.origin.x - cell.bounds.x for cell in cells] == [-22, -12, 0, -22]
    assert cells[2].ink is None
    for cell in (cells[0], cells[1], cells[3]):
        assert cell.ink is not None
        assert cell.ink.x == cell.origin.x + 25


def test_multiscript_bidi_and_cjk_fallback_compile():
    load_font(FONTS / "DejaVuSans.ttf")
    load_font(FONTS / "KaraTestCJK.ttf")
    scene = Scene(width=640, height=360, start=0.0, end=2.0).add(
        TextDraw(
            text="אבג A 時々",
            start=0.0,
            end=2.0,
            position=Vec2(320.0, 180.0),
            font="DejaVu Sans",
            size=40.0,
        )
    )
    hook = scene.compile_hook()
    assert b"//!HOOK MAIN" in hook


def test_portable_fonts_cover_each_track_using_a_shared_document():
    primary = load_font(FONTS / "KaraTestPrimary.ttf")
    load_font(FONTS / "KaraTestCJK.ttf")
    line = LyricSource("shared", 2, 3, "A時", (LyricUnit(0, 2, (LyricSegment(2, 3, "時"),)),))
    song = Document.from_lyrics((line,))
    scene = Scene().add(
        Track(song, font=primary, rows=1),
        Group((Track(song, font=primary, ruby_font=primary, rows=1, anchor="top"),)),
    )
    payload, faces = scene.export_portable()
    assert len(faces) == 2
    assert compile_hook(payload, fonts=faces) == scene.compile_hook()


def test_portable_font_resources_preserve_caller_fonts_and_resolved_indices():
    supplied = FontSource((FONTS / "KaraTestPrimary.ttf").read_bytes())
    scene = Scene().add(TextDraw("A", 0, 1, Vec2(80, 40), fonts=(0,)))
    payload, fonts = scene.export_portable(fonts=[supplied])
    assert fonts == [supplied]
    assert compile_hook(payload, fonts=fonts) == scene.compile_hook(fonts=[supplied])

    family = load_font(FONTS / "KaraTestCJK.ttf")
    scene.add(TextDraw("時", 0, 1, Vec2(180, 40), font=family))
    payload, fonts = scene.export_portable(fonts=[supplied])
    assert fonts[0] is supplied
    assert fonts[1].data == (FONTS / "KaraTestCJK.ttf").read_bytes()
    assert compile_hook(payload, fonts=fonts) == scene.compile_hook(fonts=[supplied])


@pytest.mark.skipif(sys.platform != "linux", reason="FONTCONFIG_FILE isolation test targets Linux")
def test_fontconfig_file_isolation_bypasses_host_cache(tmp_path: Path):
    config = tmp_path / "fonts.conf"
    config.write_text(
        '<?xml version="1.0"?><fontconfig><dir>'
        + escape(str(FONTS.resolve()))
        + "</dir></fontconfig>",
        encoding="utf-8",
    )
    code = """
from kara_templater import resolve_font
primary = resolve_font("Kara Test Primary")
assert primary["registered"] is False, primary
assert primary["match"] == "family"
assert resolve_font("KaraTestPrimary-Regular")["match"] == "alias"
for name in ("sans-serif", "system-ui", "mono"):
    assert resolve_font(name)["match"] == "generic"
assert primary["family"] == "Kara Test Primary", primary
fallback = resolve_font("NonexistentFamilyXYZ")
assert fallback["family"] == "DejaVu Sans", fallback
assert fallback["match"] == "fallback"
"""
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
        env={
            **os.environ,
            "FONTCONFIG_FILE": str(config),
            "FONTCONFIG_PATH": str(tmp_path),
        },
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_linux_process_loads_zero_c_font_libraries():
    if sys.platform != "linux":
        return
    resolve_font("sans-serif")
    maps = Path("/proc/self/maps").read_text(encoding="utf-8", errors="ignore").lower()
    for forbidden in ("libass", "libfreetype", "libharfbuzz", "libfribidi", "libfontconfig"):
        assert forbidden not in maps, f"unexpected C library loaded: {forbidden}"
