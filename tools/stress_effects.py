"""Compile reproducible full-song workloads, reporting one JSON result per case."""

import argparse
import json
import random
import subprocess
import sys
import time
import warnings
from dataclasses import dataclass, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from kara_templater import (
    Color,
    Document,
    Glow,
    Gradient,
    LyricSegment,
    LyricSource,
    LyricUnit,
    ParticlePreset,
    Scanline,
    Scene,
    SecondaryOutline,
    StippleDissolve,
    StippleWake,
    Track,
    TransitionKind,
    TransitionPreset,
    VariableBlur,
    Vec2,
    WipeHighlight,
)

BLUE = Color.hex("#68d8ff")
PINK = Color.hex("#ff88cc")


@dataclass(frozen=True)
class Song:
    lines: int = 64
    length: int = 14
    size: int = 80
    scale: int = 1
    period: float = 3.5
    kanji: int = 240
    ruby: bool = True

    def document(self) -> Document:
        rng = random.Random(42)
        kana = "あいうえおかきくけこさしすせそたちつてとなにぬねのはひふへほまみむめもやゆよらりるれろわをん"
        # Keep a mix of frequent kana and less frequently repeated dense glyphs.
        dense = rng.sample(range(0x4E00, 0x9FA0), self.kanji)
        lines = []
        for row in range(self.lines):
            start = 4 + row * self.period
            step = (self.period - 0.2) / self.length
            text = ""
            units = []
            for i in range(self.length):
                ideograph = rng.random() < 0.45
                text += chr(rng.choice(dense)) if ideograph else rng.choice(kana)
                reading = (
                    rng.choice(kana) + rng.choice(kana)
                    if self.ruby and ideograph
                    else None
                )
                segment = LyricSegment(
                    start + i * step, start + (i + 1) * step, reading
                )
                units.append(LyricUnit(i, i + 1, (segment,)))
            lines.append(
                LyricSource(
                    str(row), start, start + self.length * step, text, tuple(units)
                )
            )
        return Document.from_lyrics(
            lines, width=1920 * self.scale, height=1080 * self.scale
        )


@dataclass(frozen=True)
class Case:
    name: str
    song: Song = Song()
    rich: bool = False
    glow: float = 0
    radius: float = 0
    axis: Literal["uniform", "vertical", "horizontal", "radial", "angle", "path"] = (
        "uniform"
    )
    layers: int = 1
    particles: ParticlePreset | None = None
    wake: float = 0
    dissolve: float = 0
    transitions: TransitionPreset | None = None

    def scene(self) -> Scene:
        doc = self.song.document()
        scale = self.song.scale
        scene = Scene(width=doc.width, height=doc.height, fps=60)
        wipe = WipeHighlight(
            color=BLUE,
            feather=8 * scale if self.rich else 0,
            pulse="utopia" if self.rich else None,
            scanline=Scanline(width=8 * scale, softness=4 * scale)
            if self.rich
            else None,
            wake=StippleWake(density=self.wake, seed=3) if self.wake else None,
            dissolve=StippleDissolve(density=self.dissolve, seed=5)
            if self.dissolve
            else None,
        )
        blur = None
        if self.radius:
            radius = self.radius * scale
            keys = (
                ((0.0, 0.0), (0.5, radius), (1.0, 0.0))
                if self.axis == "uniform"
                else ((0.0, -60.0), (1.0, 90.0))
            )
            blur = VariableBlur(
                keys,
                max_blur=radius,
                axis=self.axis,
                angle=35 if self.axis == "angle" else 0,
                path=(Vec2(0, 0), Vec2(60, 40), Vec2(100, 10))
                if self.axis == "path"
                else (),
            )
        track = Track(
            source=doc,
            font="Noto Sans CJK JP",
            size=self.song.size * scale,
            border=3 * scale,
            highlight=wipe,
            particles=self.particles,
            preview=min(3, self.song.period),
            transitions=self.transitions,
            glow=Glow(BLUE, border=5 * scale, blur=self.glow * scale)
            if self.glow
            else None,
            after_glow=Glow(PINK, border=5 * scale, blur=self.glow * scale)
            if self.glow
            else None,
            gradient=Gradient(((0.0, BLUE), (1.0, PINK))) if self.rich else None,
            secondary_outline=SecondaryOutline(width=2 * scale, color=PINK)
            if self.rich
            else None,
            shadow=Vec2(2 * scale, 3 * scale) if self.rich else Vec2(),
        )
        for i in range(1, self.layers):
            scene.add(
                replace(
                    track,
                    id=f"overlay{i}",
                    layout_role="overlay",
                    highlight=replace(wipe, scanline=None),
                    variable_blur=blur,
                    border=(3 + i) * scale,
                    particles=None,
                    secondary_outline=None,
                    glow=None,
                    after_glow=None,
                )
            )
        scene.add(replace(track, variable_blur=blur if self.layers == 1 else None))
        return scene


def cases() -> list[Case]:
    normal = Song()
    fast = Song(lines=96, length=18, period=2, size=70, kanji=420)
    long = Song(lines=120, length=16, period=3, size=80, kanji=600)
    result: list[Case] = []
    for label, song in [
        ("normal", normal),
        ("fast", fast),
        ("long", long),
        ("4k", Song(scale=2)),
    ]:
        result.extend(
            [
                Case(label, song),
                Case(
                    label + "-rich",
                    song,
                    rich=True,
                    glow=8,
                    transitions=TransitionPreset("char_fade", "fade"),
                ),
                Case(label + "-focus", song, radius=8),
                Case(label + "-layers", song, rich=True, glow=8, radius=8, layers=2),
            ]
        )
    for value in (2, 4, 8, 12, 16, 24):
        result.append(Case(f"blur-{value}", radius=value))
        result.append(Case(f"glow-{value}", rich=True, glow=value))
    for axis in ("vertical", "horizontal", "radial", "angle", "path"):
        result.append(Case(axis, radius=8, axis=axis, rich=True))
    for kind in ("twinkle", "petal", "snow", "ripple", "note"):
        result.append(
            Case(kind, rich=True, glow=6, particles=ParticlePreset(kind, seed=1))
        )
    for rate in (6, 18, 36):
        result.append(
            Case(
                f"stars-{rate}",
                fast,
                particles=ParticlePreset("twinkle", seed=2, rate=rate),
            )
        )
    for density in (0.5, 1.0, 2.0):
        result.append(Case(f"wake-{density}", rich=True, wake=density))
        result.append(Case(f"peel-{density}", dissolve=density))
    transitions: list[tuple[TransitionKind, TransitionKind]] = [
        ("tilt_pop", "spin_flip"),
        ("write", "unwrite"),
        ("wave_in", "scatter_out"),
        ("assemble_in", "dissolve_out"),
        ("tracking_in", "stretch_out"),
    ]
    for enter, exit_kind in transitions:
        result.append(
            Case(
                enter, rich=True, glow=6, transitions=TransitionPreset(enter, exit_kind)
            )
        )
    for style in ("path", "stipple"):
        result.append(
            Case(
                f"morph-{style}",
                transitions=TransitionPreset(morph=0.6, morph_style=style),
            )
        )
    for label, song in [
        ("large-type", Song(size=108, lines=90, kanji=380)),
        ("dense-4k", Song(lines=96, scale=2, kanji=400)),
    ]:
        result.extend(
            [
                Case(label + "-fine", song, radius=2),
                Case(label + "-pulse", song, rich=True, radius=8),
                Case(label + "-layers", song, rich=True, glow=8, layers=2, radius=8),
                Case(label + "-triple", song, rich=True, glow=8, layers=3, radius=8),
                Case(
                    label + "-stretch",
                    song,
                    rich=True,
                    glow=8,
                    transitions=TransitionPreset("tracking_in", "stretch_out"),
                ),
            ]
        )
    result.extend(
        [
            Case("long-triple", long, rich=True, glow=8, layers=3, radius=8),
            Case("4k-triple", Song(scale=2), rich=True, glow=8, layers=3, radius=8),
            Case(
                "no-ruby",
                Song(ruby=False),
                rich=True,
                glow=12,
                transitions=TransitionPreset("tilt_pop", "spin_flip"),
            ),
            Case(
                "combined",
                fast,
                rich=True,
                glow=6,
                wake=1.5,
                particles=ParticlePreset("twinkle", seed=3, rate=18),
                transitions=TransitionPreset("wave_in", "scatter_out"),
            ),
        ]
    )
    # Combine the longest lyrics with 4K. Include both atlas-heavy and
    # command-heavy effects so they compete for the same data texture.
    by_name = {case.name: case for case in result}
    for name in (
        "blur-24",
        "path",
        "stars-36",
        "peel-2.0",
        "morph-path",
        "dense-4k-fine",
        "dense-4k-layers",
        "dense-4k-triple",
        "dense-4k-stretch",
        "combined",
    ):
        result.append(
            replace(
                by_name[name],
                name="long-4k-" + name.removeprefix("dense-4k-"),
                song=replace(long, scale=2),
            )
        )
    return result


def run(case: Case, path: Path) -> dict[str, object]:
    import resource

    result: dict[str, object] = {"case": case.name}
    start = time.perf_counter()
    with warnings.catch_warnings(record=True) as caught:
        try:
            scene = case.scene()
            built = time.perf_counter()
            scene.export(path)
            done = time.perf_counter()
            with path.open("rb") as stream:
                assert stream.readline() == b"//!TEXTURE KARAMASK\n"
                w, h = map(int, stream.readline().split()[1:])
                stream.readline()
                stream.readline()
                stream.seek(w * h * 2 + 2, 1)
                assert stream.readline() == b"//!TEXTURE KARADATA\n"
                dw, dh = map(int, stream.readline().split()[1:])
            result.update(
                build=round(built - start, 3),
                export=round(done - built, 3),
                mask=[w, h],
                data=[dw, dh],
                mib=round(path.stat().st_size / 2**20, 2),
            )
        except Exception as error:
            result["error"] = str(error)
        result["warnings"] = [str(w.message) for w in caught]
    result["peak_mib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("names", nargs="*")
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--keep", type=Path)
    args = parser.parse_args()
    by_name = {case.name: case for case in cases()}
    failed = False
    for name in args.names or by_name:
        if name not in by_name:
            parser.error(f"unknown case {name}")
        if args.child:
            with TemporaryDirectory() as tmp:
                root = args.keep or Path(tmp)
                root.mkdir(exist_ok=True, parents=True)
                print(json.dumps(run(by_name[name], root / f"{name}.hook")))
            return
        cmd = [sys.executable, "-m", "tools.stress_effects", "--child", name]
        if args.keep:
            cmd.extend(["--keep", str(args.keep)])
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
        except subprocess.TimeoutExpired:
            result = {"case": name, "error": "compilation exceeded 90 seconds"}
        else:
            result = (
                json.loads(proc.stdout)
                if not proc.returncode
                else {"case": name, "error": proc.stderr or f"exit {proc.returncode}"}
            )
        failed |= "error" in result
        print(json.dumps(result), flush=True)
    sys.exit(int(failed))


if __name__ == "__main__":
    main()
