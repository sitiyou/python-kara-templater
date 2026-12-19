"""Cross 1080p lyric presets at high settings, then repeat heavy cases at song length."""

import argparse
import json
import sys
import time
import warnings
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal, get_args

import kara_templater as kt
from kara_templater.particles import ParticleKind
from tools.stress_effects import BLUE, PINK, Song

# Directional names follow the public TransitionKind contract.
KINDS = get_args(kt.TransitionKind)
ENTRIES = [k for k in KINDS if not k.endswith("_out") and k != "unwrite"] + ["four_way"]
EXITS = [k for k in KINDS if not k.endswith("_in") and k not in ("tilt_pop", "write")]
AXES = ("uniform", "vertical", "horizontal", "angle", "path", "radial")
CLIP = Song(lines=2, length=5, size=108, period=2)
FULL = Song(lines=120, length=14, size=96, period=2.5, kanji=600)
Preset = tuple[
    kt.TransitionKind | Literal["four_way"], kt.TransitionKind, ParticleKind, str
]


def scene(song: Song, names: Preset, index: int) -> kt.Scene:
    enter, exit_kind, particle, highlight = names
    axis = AXES[index % len(AXES)]
    blur = kt.VariableBlur(
        ((0, 0), (0.5, 16), (1, 0)) if axis == "uniform" else ((0, -96), (1, 96)),
        max_blur=16,
        axis=axis,
        angle=70 if axis == "angle" else 0,
        path=(kt.Vec2(-80, 0), kt.Vec2(0, 60), kt.Vec2(80, -30))
        if axis == "path"
        else (),
    )
    band = kt.Scanline(width=24, softness=12)
    mode: kt.Highlight
    if highlight == "wipe":
        mode = kt.WipeHighlight(
            BLUE,
            feather=24,
            angle=56,
            reverse=True,
            front_color=PINK,
            scanline=band,
            pacing=("continuous", "notes", "readings")[index % 3],
            pulse=("zoom", "utopia", kt.ScalePulse(1.45, 0.2))[index // 3 % 3],
            curve_level=5,
            wake=kt.StippleWake(density=2, lifetime=1.2),
            dissolve=kt.StippleDissolve(density=2, lifetime=1.8),
        )
    elif highlight == "contour":
        mode = kt.ContourHighlight(BLUE, band)
    else:
        mode = kt.SwitchHighlight(BLUE, ruby_color=PINK, outline_color=BLUE)
    stops = ((0.0, BLUE), (0.5, PINK), (1.0, BLUE))
    track = kt.Track(
        song.document(),
        font="Noto Sans CJK JP",
        size=song.size,
        border=6,
        shadow=kt.Vec2(8, -8),
        highlight=mode,
        variable_blur=blur,
        gradient=kt.Gradient(stops, target="both"),
        after_gradient=kt.Gradient(stops, axis="horizontal", target="both"),
        glow=kt.Glow(BLUE, 8, 20),
        after_glow=kt.Glow(PINK, 8, 20),
        secondary_outline=kt.SecondaryOutline(5, PINK),
        after_secondary_outline=kt.SecondaryOutline(5, BLUE),
        stroke_flash=True,
        particles=kt.ParticlePreset(particle, rate=36, size=0.85, seed=7),
        transitions=kt.TransitionPreset(
            kt.four_way_in() if enter == "four_way" else enter,
            exit_kind,
            enter_duration=1.2,
            exit_duration=1.2,
            stagger=0.85,
            seed=8,
        ),
    )
    return kt.Scene(width=1920, height=1080, fps=60).add(track)


def compile_clip(item: tuple[int, Preset]) -> dict[str, object]:
    index, names = item
    return run(CLIP, names, index // 3)


def run(song: Song, names: Preset, index: int) -> dict[str, object]:
    result: dict[str, object] = {
        "case": names,
        "variant": index,
        "axis": AXES[index % len(AXES)],
        "lines": song.lines,
    }
    start = time.monotonic()
    with warnings.catch_warnings(record=True) as caught:
        try:
            s = scene(song, names, index)
            if song == FULL:
                with TemporaryDirectory() as tmp:
                    size = s.export(Path(tmp) / "song.hook").stat().st_size
            else:
                size = len(s.compile_hook())
            result["mib"] = round(size / 2**20, 2)
        except Exception as exc:
            result["error"] = str(exc)
        result["warnings"] = [str(w.message) for w in caught]
    result["seconds"] = round(time.monotonic() - start, 3)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    cases = product(
        ENTRIES, EXITS, get_args(ParticleKind), ("wipe", "contour", "switch")
    )
    failed = False
    with ProcessPoolExecutor(args.jobs) as pool:
        for row in pool.map(compile_clip, enumerate(cases), chunksize=12):
            failed |= "error" in row
            print(json.dumps(row), flush=True)
    heavy: tuple[tuple[kt.TransitionKind, kt.TransitionKind], ...] = (
        ("stretch_in", "stretch_out"),
        ("glow_in", "glow_out"),
        ("assemble_in", "dissolve_out"),
        ("write", "unwrite"),
        ("tracking_in", "scatter_out"),
        ("wave_in", "converge_out"),
    )
    for i, (enter, exit_kind) in enumerate(heavy):
        for mode in ("wipe", "contour"):
            row = run(FULL, (enter, exit_kind, "twinkle", mode), i)
            failed |= "error" in row
            print(json.dumps(row), flush=True)
    sys.exit(int(failed))


if __name__ == "__main__":
    main()
