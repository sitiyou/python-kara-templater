"""End-to-end compilation latency check against the 330 ms hot-path baseline."""

import time

from kara_templater import (
    Color,
    Document,
    Glow,
    Gradient,
    Scanline,
    Scene,
    SecondaryOutline,
    Track,
    TransitionPreset,
    WipeHighlight,
)


def _synthetic_full_song_ass(lines: int = 32) -> str:
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,sans-serif,54,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,3,0,2,40,40,40,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    rows = []
    for i in range(lines):
        t0 = i * 4
        t1 = t0 + 3
        s0 = f"0:{t0 // 60:02d}:{t0 % 60:02d}.00"
        s1 = f"0:{t1 // 60:02d}:{t1 % 60:02d}.50"
        rows.append(
            f"Dialogue: 0,{s0},{s1},Default,,0,0,0,,{{\\k40}}Ka{{\\k40}}ra{{\\k50}}o{{\\k50}}ke "
            f"{{\\k40}}line {{\\k40}}num{{\\k40}}ber {{\\k50}}{i + 1:02d}"
        )
    return header + "\n".join(rows) + "\n"


def test_full_song_hot_compile_beats_330ms_baseline():
    doc = Document.parse(_synthetic_full_song_ass(32))
    scene = Scene(width=1920, height=1080).add(
        Track(
            source=doc,
            font="sans-serif",
            size=54.0,
            border=3.0,
            color=Color.hex("#ffffff"),
            outline_color=Color.hex("#0f172a"),
            highlight=WipeHighlight(
                color=Color.hex("#f43f5e"),
                feather=12.0,
                pulse="utopia",
                scanline=Scanline(color=Color.hex("#ffffff"), width=8.0, softness=4.0, strength=0.9),
            ),
            glow=Glow(color=Color.hex("#f43f5e"), border=4.0, blur=8.0, opacity=0.65),
            secondary_outline=SecondaryOutline(width=3.0, color=Color.hex("#1e1b4b")),
            gradient=Gradient(stops=((0.0, Color.hex("#ffffff")), (1.0, Color.hex("#dbeafe")))),
            transitions=TransitionPreset(enter="char_fade", exit="fade", enter_duration=0.25, exit_duration=0.25),
        )
    )
    warmup = scene.compile_hook()
    assert b"//!HOOK MAIN" in warmup

    t0 = time.perf_counter()
    hook = scene.compile_hook()
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert b"//!HOOK MAIN" in hook
    assert elapsed_ms < 330.0, f"hot compile took {elapsed_ms:.1f} ms (limit 330 ms)"
