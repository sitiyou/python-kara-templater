"""The installed metrics engine must operate independently of C font/subtitle libraries."""

import sys
from pathlib import Path

import pytest

from kara_templater import Lifetime, TextObject, _core, _metrics, outline_text


def test_native_font_geometry_is_standalone():
    width, height, _, baseline, glyphs = _metrics.text_shape(
        "sans-serif", 32, 0, 0, 100, 100, 0, 1, "Hello"
    )
    assert width > 0 and height >= baseline > 0
    assert len(glyphs) == 5 and all(glyph[0] for glyph in glyphs)
    if sys.platform == "linux":
        maps = Path("/proc/self/maps").read_text().splitlines()
        for forbidden in (
            "/libass.so",
            "/libfreetype.so",
            "/libharfbuzz.so",
            "/libfribidi.so",
            "/libfontconfig.so",
        ):
            assert not any(forbidden in line for line in maps), f"unexpected C library: {forbidden}"


def test_shaped_font_scale_uses_windows_cell_height():
    # This subset has a 1000-unit em, a 1209-unit Windows cell and a
    # 1210-unit hhea cell. Placement and contours must share the ASS scale.
    from kara_templater.fonts import load_font

    face = load_font(Path(__file__).parent / "fonts/KaraTestCJK.ttf")
    _, _, _, _, glyphs = _metrics.text_shape(face.family, 100, 0, 0, 100, 100, 0, 1, "時")
    assert glyphs[0][3][3] == 1000 / 1209


def test_portable_font_stack_preserves_bidi_and_fallback():
    from kara_templater.fonts import load_font

    for filename in ("DejaVuSans.ttf", "KaraTestCJK.ttf"):
        load_font(Path(__file__).parent / "fonts" / filename)
    w, h, descent, baseline, glyphs = _metrics.text_shape(
        "DejaVu Sans", 37.5, 0, 0, 80, 110, .3, 1, "אבג A\n時々"
    )
    assert w > 0 and h > baseline > 0 and descent >= 0
    assert len(glyphs) == 7
    # Hebrew RTL glyphs appear in visual order and CJK fallback resolves cleanly.
    assert glyphs[0][2][0] < glyphs[3][2][0]
    assert sum(1 for g in glyphs if g[0]) == 6


def test_resolved_missing_glyph_metrics_and_outline_diagnostics():
    from kara_templater.fonts import load_font

    for filename in ("DejaVuSans.ttf", "KaraTestCJK.ttf"):
        load_font(Path(__file__).parent / "fonts" / filename)
    args = ("DejaVu Sans", 37.5, 0, 0, 80, 110, .3, 1, "A\\N時\U0010ffff時")
    w, h, descent, _ = _metrics.text_extents(*args, 0., True, 2.)
    assert w > 0 and h > 0 and descent >= 0
    with pytest.raises(ValueError, match="missing glyph for U\\+10FFFF"):
        _metrics.text_shape(*args, 0., True)


def test_registered_webfont_keeps_multiline_positions_and_replaces_cached_face(tmp_path):
    from fontTools.ttLib import TTFont

    from kara_templater.fonts import load_font

    with TTFont(Path(__file__).parent / "fonts/KaraTestPrimary.ttf") as font:
        family = "Kara Compressed Test"
        names = font["name"]
        for record in names.names:
            if record.nameID in (1, 4, 6, 16):
                names.setName(family, record.nameID, record.platformID, record.platEncID, record.langID)
        ttf, woff = tmp_path / "primary.ttf", tmp_path / "primary.woff"
        font.save(ttf)
        font.flavor = "woff"
        font.save(woff)

    assert load_font(ttf).family == family
    args = (family, 37.25, 1, 1, 83., 117., -.3, 1, "A\\hA\\N\tA\u2060A")
    outlines = _metrics.text_shape(*args)
    bounds = _metrics.text_extents(*args, 0., False, 1.5)
    assert load_font(woff).family == family
    source, _, resolved_family, _ = _core.system_primary_face(family, True, True, 0)
    assert isinstance(source, bytes) and resolved_family == family
    assert _metrics.text_shape(*args) == outlines
    assert _metrics.text_extents(*args, 0., False, 1.5) == bounds


def test_positioned_outline_across_faces_and_alignments():
    from kara_templater.fonts import load_font

    for filename in ("DejaVuSans.ttf", "KaraTestCJK.ttf"):
        load_font(Path(__file__).parent / "fonts" / filename)
    nodes = [TextObject(id="word", text="אבג B\n時", font="DejaVu Sans", font_size=37.5,
                        alignment=a, spacing=.3, lifetime=Lifetime(0, 1)) for a in (1, 5, 9)]
    outlines = [outline_text(n) for n in nodes]
    for outline in outlines:
        assert outline.path is not None and len(outline.path.contours) > 0
        assert outline.layout_bounds.width > 0 and outline.layout_bounds.height > 0
        assert len(outline.fonts) >= 2
        assert all(f.em_ratio > 0 for f in outline.fonts)
