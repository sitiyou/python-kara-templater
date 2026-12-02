"""Hook-only command-line interface for kara-templater v2.0."""

from __future__ import annotations

import argparse
import runpy
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Literal, cast

from .ass import Document
from .motion import TransitionPreset
from .scene import Scene
from .track import Highlight, SwitchHighlight, Track, WipeHighlight
from .types import DEFAULT_LYRIC_SIZE, Color


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="kara-templater",
        description="Compile timed ASS karaoke lyrics into a standalone libplacebo Hook shader.",
    )
    parser.add_argument("input", type=Path, help="Input timed ASS file.")
    parser.add_argument("output", type=Path, help="Output .hook file (or directory with --resources).")
    parser.add_argument("--effect", type=Path, help="Python module exposing build(document) -> Scene.")
    parser.add_argument(
        "--resources",
        action="store_true",
        help="Write unpacked shader, textures, and Vulkan sources to the output directory.",
    )
    parser.add_argument("--font", default=None, help="Override desktop font family name.")
    parser.add_argument("--size", type=float, default=None, help="Override body font size in script px.")
    parser.add_argument("--border", type=float, default=2.0, help="Primary outline width.")
    parser.add_argument("--before", default="#ffffff", help="Unsung fill color (#RRGGBB).")
    parser.add_argument("--after", default="#ff66aa", help="Sung highlight color (#RRGGBB).")
    parser.add_argument("--outline", default="#000000", help="Outline color (#RRGGBB).")
    parser.add_argument(
        "--highlight",
        choices=("wipe", "switch", "none"),
        default="wipe",
        help="Karaoke highlight style.",
    )
    parser.add_argument(
        "--pulse",
        choices=("none", "utopia", "zoom"),
        default="none",
        help="Optional note onset pulse preset.",
    )
    parser.add_argument("--fade-in-ms", type=float, default=250.0, help="Line entrance fade (ms).")
    parser.add_argument("--fade-out-ms", type=float, default=250.0, help="Line exit fade (ms).")
    parser.add_argument("--fps", type=float, default=60.0, help="Fallback frame rate when PTS is absent.")
    parser.add_argument("--max-bytes", type=int, default=None, help="Maximum Hook byte budget.")
    return parser


def _default_scene(doc: Document, args: argparse.Namespace) -> Scene:
    font_size = args.size
    if font_size is None:
        font_size = doc.styles[0].fontsize if doc.styles else DEFAULT_LYRIC_SIZE
    highlight: Highlight | None
    if args.highlight == "none":
        highlight = None
    elif args.highlight == "switch":
        highlight = SwitchHighlight(color=Color.hex(args.after))
    else:
        pulse = None if args.pulse == "none" else cast(Literal["utopia", "zoom"], args.pulse)
        highlight = WipeHighlight(color=Color.hex(args.after), pulse=pulse)

    transitions = TransitionPreset(
        enter="fade" if args.fade_in_ms > 0 else "none",
        exit="fade" if args.fade_out_ms > 0 else "none",
        enter_duration=max(args.fade_in_ms, 0.0) / 1000.0,
        exit_duration=max(args.fade_out_ms, 0.0) / 1000.0,
    )
    track = Track(
        source=doc,
        font=args.font,
        size=font_size,
        border=args.border,
        color=Color.hex(args.before),
        outline_color=Color.hex(args.outline),
        highlight=highlight,
        transitions=transitions,
    )
    return Scene(width=doc.width, height=doc.height, fps=args.fps).add(track)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for `python -m kara_templater` and `kara-templater`."""
    args = _build_parser().parse_args(argv)
    doc = Document.load(args.input)
    if args.effect is not None:
        ns = runpy.run_path(str(args.effect))
        builder = ns.get("build")
        if not callable(builder):
            raise SystemExit(f"{args.effect} must define a callable build(document) -> Scene")
        scene = cast(Callable[[Document], Scene], builder)(doc)
    else:
        scene = _default_scene(doc, args)

    if args.resources:
        scene.export_resources(args.output)
    else:
        scene.export(args.output, max_bytes=args.max_bytes)
    return 0


if __name__ == "__main__":
    sys.exit(main())
