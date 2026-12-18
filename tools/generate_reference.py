"""Generate Markdown API reference pages for kara-templater."""

from __future__ import annotations

import inspect
from pathlib import Path
from types import UnionType
from typing import Union, get_args, get_origin

import kara_templater as kt

ROOT = Path(__file__).resolve().parents[1]
REF_DIR = ROOT / "docs" / "reference"

SECTIONS: list[tuple[str, str, list[str]]] = [
    (
        "scenes.md",
        "Scenes & Compilation",
        [
            "Scene",
            "PreparedScene",
            "LineRef",
            "LyricAnchor",
            "LayoutReport",
            "LayoutTrack",
            "LayoutTransform",
            "LayoutHandoff",
            "LayoutConflict",
            "LayoutLineLocation",
            "MeasuredCountIn",
            "MeasuredCue",
            "MeasuredCuePart",
            "MeasuredCueClip",
            "MeasuredGlyph",
            "Interval",
            "SweepTiming",
            "Animation",
            "GlyphBinding",
            "GlyphContext",
            "SweepBinding",
            "SweepHit",
            "MeasuredLine",
            "MeasuredSpan",
            "MeasuredSyllable",
            "TextDraw",
            "PathDraw",
            "AlphaLevels",
            "LinearField",
            "BackingLayer",
            "CaptionDirection",
            "CaptionEffect",
            "CaptionStyle",
            "FocusSweep",
            "InkDevelop",
            "OpacityMask",
            "Stagger",
            "ClusterMotion",
            "compose",

            "Icon",
            "PathMorph",
        "StippleMotif",
        "StippleVignette",
            "Group",
            "compile_hook",
            "wasm_assets_dir",
        ],
    ),
    (
        "tracks.md",
        "Tracks & Karaoke Highlights",
        [
            "Track",
            "TrackRow",
            "SoloLine",
            "RowContinuity",
            "RowFit",
            "LyricSpan",
            "LyricSymbol",
            "LyricWipe",
            "ChannelStyle",
            "ParticlePreset",
            "LyricEffect",
            "FragmentClip",
            "LyricFragment",
            "LyricReplacement",
            "WipeHighlight",
            "ContourHighlight",
            "ScalePulse",
            "SwitchHighlight",
            "Highlight",
            "Scanline",
        "StippleDissolve",
        "StippleWake",
        ],
    ),
    (
        "paint.md",
        "Brushes, Gradients & WGSL Materials",
        [
            "Brush",
            "VariableBlur",
            "Gradient",
            "DrawGradient",
            "Glow",
            "SecondaryOutline",
            "Extrusion",
            "ShaderPaint",
            "PaintInput",
            "MaterialClip",
        ],
    ),
    (
        "motion.md",
        "Motion, Keyframes & Presets",
        [
            "Motion",
            "Keyframe",
            "ShaderMotion",
            "TransitionPreset",
            "PostSweep",
            "PhaseMotion",
            "Slide",
            "four_way_in",
            "TransitionKind",
            "TransitionUnit",
            "sample_keyframes",
            "lerp_motion",
            "fade_in_out",
            "keyframes_from_points",
        ],
    ),
    (
        "documents.md",
        "ASS Input & Structured Lyrics",
        [
            "Document",
            "AssStyle",
            "AssEvent",
            "LyricSource",
            "LyricUnit",
            "LyricSegment",
            "LyricCue",
            "CueIcon",
            "CuePath",
            "CuePlacement",
            "CuePreset",
            "SignalCue",
            "WipeCue",
            "StepWipeCue",
            "TextCue",
            "BarsCue",
            "VolumeCue",
            "ChapterCue",
            "CountInClock",
            "SourceFilter",
        ],
    ),
    (
        "fonts.md",
        "Desktop & Portable Fonts",
        [
            "FontSource",
            "FontSpec",
            "load_font",
            "resolve_font",
        ],
    ),
    (
        "geometry.md",
        "Vector Paths & Geometry",
        [
            "VectorPath",
            "Contour",
            "Vec2",
            "Rect",
        ],
    ),
    (
        "types.md",
        "Colors, Expressions & Curves",
        [
            "Color",
            "LengthExpr",
            "EasingName",
            "Curve",
            "px",
            "em",
        ],
    ),
]


def _format_alias(obj: object) -> str:
    if get_origin(obj) in (UnionType, Union):
        return " | ".join(_format_alias(arg) for arg in get_args(obj))
    if inspect.isclass(obj):
        return obj.__name__
    return str(obj).replace("typing.", "").replace("collections.abc.", "")


def _format_obj(name: str, obj: object) -> list[str]:
    lines = [f"## `{name}`", ""]
    if get_origin(obj) is not None:
        return [*lines, "```python", f"{name} = {_format_alias(obj)}", "```", ""]

    doc = inspect.getdoc(obj)
    if doc:
        lines.append(doc)
        lines.append("")
    if inspect.isclass(obj):
        if obj is not kt.PreparedScene:
            sig = inspect.signature(obj)
            lines.extend(["```python", f"{name}("])
            keyword_only = False
            for param in sig.parameters.values():
                if param.kind is inspect.Parameter.KEYWORD_ONLY and not keyword_only:
                    lines.append("    *,")
                    keyword_only = True
                if isinstance(param.annotation, str):
                    # Use the source spelling, including parameterized types and aliases.
                    declaration = f"{param.name}: {param.annotation}"
                    if param.default is not inspect.Parameter.empty:
                        declaration += f" = {param.default!r}"
                else:
                    declaration = str(param)
                lines.append(f"    {declaration},")
            lines.extend([")", "```", ""])
        properties = [
            (attr, member.fget)
            for attr, member in inspect.getmembers_static(obj)
            if not attr.startswith("_") and isinstance(member, property) and member.fget is not None
        ]
        if properties:
            lines.extend(["### Properties", ""])
            for attr, getter in properties:
                annotation = inspect.signature(getter).return_annotation
                suffix = "" if annotation is inspect.Signature.empty else (
                    f": {annotation}" if isinstance(annotation, str) else f": {inspect.formatannotation(annotation)}"
                )
                summary = (inspect.getdoc(getter) or "").splitlines()
                lines.append(f"- `{name}.{attr}{suffix}`" + (f" — {summary[0]}" if summary else ""))
            lines.append("")
        methods = [
            (mname, member)
            for mname, member in inspect.getmembers(obj)
            if not mname.startswith("_") and (inspect.isfunction(member) or inspect.ismethod(member))
        ]
        if methods:
            lines.append("### Methods")
            lines.append("")
            for mname, member in methods:
                sig = inspect.signature(member)
                mdoc = (inspect.getdoc(member) or "").splitlines()
                summary = mdoc[0] if mdoc else ""
                lines.append(f"- `{name}.{mname}{sig}`" + (f" — {summary}" if summary else ""))
            lines.append("")
    elif callable(obj):
        sig = inspect.signature(obj)
        lines.append("```python")
        lines.append(f"def {name}{sig}")
        lines.append("```")
        lines.append("")
    else:
        lines.append("```python")
        lines.append(f"{name} = {obj!r}")
        lines.append("```")
        lines.append("")
    return lines


def render_pages() -> dict[str, str]:
    """Render all API reference markdown files keyed by filename."""
    covered = {name for _, _, names in SECTIONS for name in names}
    exported = set(kt.__all__)
    missing = sorted(exported - covered)
    extra = sorted(covered - exported)
    if missing or extra:
        raise RuntimeError(f"reference catalog out of sync with __all__: missing={missing}, extra={extra}")

    pages: dict[str, str] = {}
    index_lines = [
        "# API Reference",
        "",
        "Public API surface for `kara-templater` (`kara_templater.__all__`).",
        "",
    ]
    for filename, title, names in SECTIONS:
        index_lines.append(f"- [{title}]({filename}) — " + ", ".join(f"`{n}`" for n in names))
        body = [f"# {title}", ""]
        for name in names:
            body.extend(_format_obj(name, getattr(kt, name)))
        pages[filename] = "\n".join(body).rstrip() + "\n"
    pages["README.md"] = "\n".join(index_lines).rstrip() + "\n"
    return pages


def main() -> int:
    REF_DIR.mkdir(parents=True, exist_ok=True)
    for filename, content in render_pages().items():
        (REF_DIR / filename).write_text(content, encoding="utf-8")
    print(f"Generated {len(SECTIONS) + 1} API reference pages in {REF_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
