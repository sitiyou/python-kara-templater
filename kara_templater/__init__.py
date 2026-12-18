"""kara-templater: single-path Rust-powered karaoke shader engine."""

from importlib import import_module
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .ass import AssEvent as AssEvent
    from .ass import AssStyle as AssStyle
    from .ass import Document as Document
    from .ass import LyricSegment as LyricSegment
    from .ass import LyricSource as LyricSource
    from .ass import LyricUnit as LyricUnit
    from .ass import SourceFilter as SourceFilter
    from .binding import Animation as Animation
    from .binding import GlyphBinding as GlyphBinding
    from .binding import GlyphContext as GlyphContext
    from .binding import SweepBinding as SweepBinding
    from .binding import SweepHit as SweepHit
    from .caption import AlphaLevels as AlphaLevels
    from .caption import BackingLayer as BackingLayer
    from .caption import CaptionDirection as CaptionDirection
    from .caption import CaptionEffect as CaptionEffect
    from .caption import CaptionStyle as CaptionStyle
    from .caption import ClusterMotion as ClusterMotion
    from .caption import FocusSweep as FocusSweep
    from .caption import InkDevelop as InkDevelop
    from .caption import LinearField as LinearField
    from .caption import OpacityMask as OpacityMask
    from .caption import Stagger as Stagger
    from .caption import compose as compose
    from .compiler import PreparedScene as PreparedScene
    from .compiler import compile_hook as compile_hook
    from .compiler import wasm_assets_dir as wasm_assets_dir
    from .cues import BarsCue as BarsCue
    from .cues import ChapterCue as ChapterCue
    from .cues import CountInClock as CountInClock
    from .cues import CuePath as CuePath
    from .cues import CuePreset as CuePreset
    from .cues import LyricCue as LyricCue
    from .cues import SignalCue as SignalCue
    from .cues import StepWipeCue as StepWipeCue
    from .cues import TextCue as TextCue
    from .cues import VolumeCue as VolumeCue
    from .cues import WipeCue as WipeCue
    from .fonts import FontSource as FontSource
    from .fonts import load_font as load_font
    from .fonts import resolve_font as resolve_font
    from .layout import Interval as Interval
    from .layout import LayoutConflict as LayoutConflict
    from .layout import LayoutHandoff as LayoutHandoff
    from .layout import LayoutLineLocation as LayoutLineLocation
    from .layout import LayoutReport as LayoutReport
    from .layout import LayoutTrack as LayoutTrack
    from .layout import LayoutTransform as LayoutTransform
    from .layout import LineRef as LineRef
    from .layout import MeasuredCountIn as MeasuredCountIn
    from .layout import MeasuredCue as MeasuredCue
    from .layout import MeasuredCueClip as MeasuredCueClip
    from .layout import MeasuredCuePart as MeasuredCuePart
    from .layout import MeasuredGlyph as MeasuredGlyph
    from .layout import MeasuredLine as MeasuredLine
    from .layout import MeasuredSpan as MeasuredSpan
    from .layout import MeasuredSyllable as MeasuredSyllable
    from .layout import SweepTiming as SweepTiming
    from .motion import Keyframe as Keyframe
    from .motion import Motion as Motion
    from .motion import PhaseMotion as PhaseMotion
    from .motion import PostSweep as PostSweep
    from .motion import ShaderMotion as ShaderMotion
    from .motion import Slide as Slide
    from .motion import TransitionKind as TransitionKind
    from .motion import TransitionPreset as TransitionPreset
    from .motion import TransitionUnit as TransitionUnit
    from .motion import fade_in_out as fade_in_out
    from .motion import four_way_in as four_way_in
    from .motion import keyframes_from_points as keyframes_from_points
    from .motion import lerp_motion as lerp_motion
    from .motion import sample_keyframes as sample_keyframes
    from .paint import Brush as Brush
    from .paint import DrawGradient as DrawGradient
    from .paint import Extrusion as Extrusion
    from .paint import Glow as Glow
    from .paint import Gradient as Gradient
    from .paint import MaterialClip as MaterialClip
    from .paint import PaintInput as PaintInput
    from .paint import SecondaryOutline as SecondaryOutline
    from .paint import ShaderPaint as ShaderPaint
    from .paint import VariableBlur as VariableBlur
    from .particles import ParticlePreset as ParticlePreset
    from .path import Contour as Contour
    from .path import VectorPath as VectorPath
    from .scene import Group as Group
    from .scene import Icon as Icon
    from .scene import LyricAnchor as LyricAnchor
    from .scene import PathDraw as PathDraw
    from .scene import PathMorph as PathMorph
    from .scene import Scene as Scene
    from .scene import StippleMotif as StippleMotif
    from .scene import StippleVignette as StippleVignette
    from .scene import TextDraw as TextDraw
    from .track import ChannelStyle as ChannelStyle
    from .track import ContourHighlight as ContourHighlight
    from .track import FragmentClip as FragmentClip
    from .track import Highlight as Highlight
    from .track import LyricEffect as LyricEffect
    from .track import LyricFragment as LyricFragment
    from .track import LyricReplacement as LyricReplacement
    from .track import LyricSpan as LyricSpan
    from .track import LyricSymbol as LyricSymbol
    from .track import LyricWipe as LyricWipe
    from .track import RowContinuity as RowContinuity
    from .track import RowFit as RowFit
    from .track import ScalePulse as ScalePulse
    from .track import Scanline as Scanline
    from .track import SoloLine as SoloLine
    from .track import StippleDissolve as StippleDissolve
    from .track import StippleWake as StippleWake
    from .track import SwitchHighlight as SwitchHighlight
    from .track import Track as Track
    from .track import TrackRow as TrackRow
    from .track import WipeHighlight as WipeHighlight
    from .types import Color as Color
    from .types import CueIcon as CueIcon
    from .types import CuePlacement as CuePlacement
    from .types import Curve as Curve
    from .types import EasingName as EasingName
    from .types import FontSpec as FontSpec
    from .types import LengthExpr as LengthExpr
    from .types import Rect as Rect
    from .types import Vec2 as Vec2
    from .types import em as em
    from .types import px as px

_EXPORTS = {
    "AlphaLevels": "caption",
    "LinearField": "caption",
    "BackingLayer": "caption",
    "CaptionDirection": "caption",
    "CaptionEffect": "caption",
    "CaptionStyle": "caption",
    "FocusSweep": "caption",
    "InkDevelop": "caption",
    "OpacityMask": "caption",
    "Stagger": "caption",
    "ClusterMotion": "caption",
    "compose": "caption",
    "Animation": "binding",
    "GlyphBinding": "binding",
    "GlyphContext": "binding",
    "SweepBinding": "binding",
    "SweepHit": "binding",
    "AssEvent": "ass",
    "AssStyle": "ass",
    "Brush": "paint",
    "VariableBlur": "paint",
    "ChannelStyle": "track",
    "Color": "types",
    "Contour": "path",
    "Curve": "types",
    "Document": "ass",
    "DrawGradient": "paint",
    "EasingName": "types",
    "Extrusion": "paint",
    "FontSource": "fonts",
    "FontSpec": "types",
    "Glow": "paint",
    "Gradient": "paint",
    "Group": "scene",
    "Icon": "scene",
    "Highlight": "track",
    "Keyframe": "motion",
    "LengthExpr": "types",
    "TrackRow": "track",
    "SoloLine": "track",
    "StippleMotif": "scene",
    "StippleVignette": "scene",
    "StippleDissolve": "track",
    "StippleWake": "track",
    "RowContinuity": "track",
    "RowFit": "track",
    "ScalePulse": "track",
    "LyricCue": "cues",
    "LyricSegment": "ass",
    "LyricSource": "ass",
    "LyricUnit": "ass",
    "LyricWipe": "track",
    "MaterialClip": "paint",
    "LyricAnchor": "scene",
    "LineRef": "layout",
    "Interval": "layout",
    "LayoutConflict": "layout",
    "LayoutHandoff": "layout",
    "LayoutLineLocation": "layout",
    "LayoutReport": "layout",
    "LayoutTrack": "layout",
    "LayoutTransform": "layout",
    "MeasuredCue": "layout",
    "MeasuredCueClip": "layout",
    "MeasuredCuePart": "layout",
    "MeasuredSyllable": "layout",
    "MeasuredCountIn": "layout",
    "MeasuredGlyph": "layout",
    "SweepTiming": "layout",
    "MeasuredLine": "layout",
    "MeasuredSpan": "layout",
    "Motion": "motion",
    "PaintInput": "paint",
    "PathDraw": "scene",
    "PathMorph": "scene",
    "PreparedScene": "compiler",
    "Rect": "types",
    "Scanline": "track",
    "Scene": "scene",
    "SecondaryOutline": "paint",
    "ShaderMotion": "motion",
    "ShaderPaint": "paint",
    "SourceFilter": "ass",
    "LyricSpan": "track",
    "LyricSymbol": "track",
    "LyricEffect": "track",
    "ContourHighlight": "track",
    "FragmentClip": "track",
    "LyricFragment": "track",
    "LyricReplacement": "track",
    "SwitchHighlight": "track",
    "TextDraw": "scene",
    "Track": "track",
    "PhaseMotion": "motion",
    "PostSweep": "motion",
    "Slide": "motion",
    "four_way_in": "motion",
    "TransitionKind": "motion",
    "TransitionPreset": "motion",
    "TransitionUnit": "motion",
    "Vec2": "types",
    "VectorPath": "path",
    "CueIcon": "types",
    "CuePath": "cues",
    "CuePlacement": "types",
    "CuePreset": "cues",
    "SignalCue": "cues",
    "StepWipeCue": "cues",
    "WipeCue": "cues",
    "TextCue": "cues",
    "BarsCue": "cues",
    "VolumeCue": "cues",
    "ChapterCue": "cues",
    "CountInClock": "cues",
    "ParticlePreset": "particles",
    "WipeHighlight": "track",
    "compile_hook": "compiler",
    "em": "types",
    "fade_in_out": "motion",
    "keyframes_from_points": "motion",
    "lerp_motion": "motion",
    "load_font": "fonts",
    "px": "types",
    "resolve_font": "fonts",
    "sample_keyframes": "motion",
    "wasm_assets_dir": "compiler",
}

__all__ = list(_EXPORTS)


def __getattr__(name: str) -> object:
    if name == "__version__":
        from importlib.metadata import version
        from pathlib import Path
        from tomllib import loads

        project = Path(__file__).resolve().parents[1] / "pyproject.toml"
        if project.is_file():
            value = loads(project.read_text(encoding="utf-8"))["project"]["version"]
        else:
            value = version("kara-templater")
        globals()[name] = value
        return value
    module = _EXPORTS.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(f".{module}", __name__), name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__) | {"__version__"})
