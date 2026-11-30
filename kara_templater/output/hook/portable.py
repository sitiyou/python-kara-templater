"""Describe authored visual layers and local vector outlines for the shared renderer."""

import json
from array import array
from collections.abc import Iterable
from dataclasses import asdict, fields, replace
from functools import lru_cache
from hashlib import sha256
from marshal import dumps as value_bytes
from math import isfinite, prod
from operator import attrgetter
from pathlib import Path
from struct import Struct, pack
from tempfile import NamedTemporaryFile

from ..._contour_stroke import ContourStroke
from ..._core import build_vector_shapes, describe_motion_layers
from ..._karaoke_motion import _LyricShaderMotion
from ..._scene_tree import SceneLeaf
from ...composition import Color
from ...easing import ProgressCurve
from ...geometry import LineSegment, Vec2, VectorPath
from ...lyrics.highlights import _FeatheredWipeClip, _HighlightStrip
from ...lyrics.materials import _GlowMix, _ScanlineTint, _solid_glow, _WipeTint
from ...object_references import FollowObject
from ...paint_fields import (
    LinearGradient,
    MaterialClip,
    PaintInput,
    PaintValue,
    _PaintTrack,
)
from ...scene import (
    RectangleClip,
    RectangleFunction,
    RectangleKeyframes,
    SceneCompileError,
    TextObject,
    VisualNode,
    _LyricPaintClip,
    _SweepClip,
)
from ...scene_animation import (
    AnimationClip,
    CurveIn,
    DriftOut,
    ScalePulse,
    ShaderMotion,
    Slide,
    StateAnimation,
    Tween,
    VisualState,
    evaluate_clips,
    local_seconds,
)
from ...scene_evaluation import SceneReferenceError
from .bands import band_key, match_band
from .clock import HookClock, next_shader_second, shader_seconds
from .composed_motion import (
    CHANNELS,
    MotionProgram,
    _program,
    motion_declaration,
    native_capture,
)
from .draws import HookDrawResolver, SampledLeaf, _ExtrusionSide
from .leaf_table import RowPasses
from .materials import _input_symbol
from .motion import _callback_times
from .wipes import Wipe, match_wipe

type Entry = dict[str, object]
type _ScheduleKey = tuple[float, tuple[int, ...], bool]
_LAYER_HEADER = Struct("<II9dII")
_TIMELINE_HEADER = Struct("<dI")
_MOTION_CLIP = Struct("<IIdd")
_VECTOR_SHAPE = Struct("<7I7d")
_SHAPE_DRAW = Struct("<6I3d")
_NO_REF = 0xffffffff


def _unsupported(node: VisualNode, feature: str) -> SceneCompileError:
    return SceneCompileError(f"portable scene cannot represent {feature}", object_id=node.id, origin=node.origin)


def _xy(v: Vec2) -> tuple[float, float]:
    return v.x, v.y


def _rgba(c: Color, opacity: float = 1) -> int:
    return c.red << 24 | c.green << 16 | c.blue << 8 | round((1 - opacity) * 255)


def _rgb(c: Color) -> tuple[float, float, float]:
    return c.red / 255, c.green / 255, c.blue / 255


def _pose(state: VisualState) -> Entry:
    data: Entry = {}
    for name in ("position", "scale", "skew"):
        value = getattr(state, name)
        if value != getattr(VisualState, name):
            data[name] = _xy(value)
    for name in ("rotation", "opacity", "border"):
        value = getattr(state, name)
        if value != getattr(VisualState, name):
            data[name] = value
    for name in ("fill", "outline"):
        color = getattr(state, name)
        if color != getattr(VisualState, name):
            data[name] = _rgb(color)
    return data


def _gradient(g: LinearGradient) -> Entry:
    result: Entry = {"axis": g.axis, "space": g.space}
    for name, ramp in (("fill", g.fill), ("outline", g.outline)):
        if ramp:
            result[name] = [(s.position, (s.color.red, s.color.green, s.color.blue)) for s in ramp.stops]
    return result


def _rectangle(owner: VisualNode, clip: RectangleClip, first: float, stop: float, fps: float | None, *, packed: bool = False) -> Entry:
    result: Entry = {"bounds": (clip.left, clip.top, clip.right, clip.bottom), "space": clip.space}
    if isinstance(clip.deform, RectangleKeyframes):
        if packed:
            result["keyData"] = clip.deform._packed_keys
        else:
            result["keys"] = clip.deform.keyframes
    elif isinstance(clip.deform, RectangleFunction):
        if fps is None:
            raise _unsupported(owner, "a rectangle callback without a sampling rate")
        region = clip.deform.function
        strip = region.portable(first, stop, fps, owner.time_origin) if type(region) is _HighlightStrip else None
        if strip is not None:
            result["highlight"] = strip
        else:
            keys = []
            for second in _callback_times(first, stop, fps):
                if second < stop:
                    clock = local_seconds(second, owner.time_origin)
                    keys.append((clock, clip.deform.sample(clock) or (0., 0., 0., 0.)))
            result["keys"] = keys
    if isinstance(clip, _SweepClip) and clip.slope:
        result["projection"] = (clip.slope, clip.pivot_y)
    return result


def _argument(value: PaintValue | PaintInput | _PaintTrack) -> object:
    if isinstance(value, _PaintTrack):
        return {"keys": value.keys}
    if isinstance(value, PaintInput):
        argument: Entry = {"input": value.name, "uniform": _input_symbol(value.name), "value": _argument(value.value)}
        if value.control is not None:
            argument["control"] = asdict(value.control)
        return argument
    if isinstance(value, Color):
        return _rgb(value)
    if isinstance(value, Vec2):
        return _xy(value)
    return value


@lru_cache(maxsize=256)
def _name(source: str, entry: str) -> str:
    return sha256((source + "\0" + entry).encode()).hexdigest()[:24]


def _contours(path: VectorPath) -> list[Entry]:
    return [
        {"start": _xy(c.start), "closed": c.closed,
         "segments": [_xy(s.end) if isinstance(s, LineSegment) else (*_xy(s.control1), *_xy(s.control2), *_xy(s.end))
                      for s in c.segments]} for c in path.contours
    ]


@lru_cache(maxsize=64)
def _band_fields(kind: type[VisualNode] | type[VisualState]) -> attrgetter[tuple[object, ...]]:
    varying = {"fill", "outline", "opacity"} if issubclass(kind, VisualState) else {"id", "state", "clip", "material"}
    return attrgetter(*(f.name for f in fields(kind) if f.compare and f.name not in varying))


class _Definitions[T: (Entry, list[Entry], tuple[int, ...])]:
    def __init__(self) -> None:
        self.entries: list[T] = []
        self.indices: dict[bytes, int] = {}

    def add(self, entry: T) -> int:
        # Compare resolved scalar data, preserving signed zeros and observing
        # custom material parameters each time, including packed rectangle keys.
        try:
            key = value_bytes(entry, 2)
        except (ValueError, TypeError):
            index = len(self.entries)
        else:
            index = self.indices.setdefault(key, len(self.entries))
        if index == len(self.entries):
            self.entries.append(entry)
        return index


class _SceneDescription:
    def __init__(self, frames: HookDrawResolver, start: float, end: float, fps: float | None, *, packed: bool = False) -> None:
        self.frames = frames
        self.start, self.end, self.fps = start, end, fps
        self.packed = packed
        self.shape_draw_data = bytearray()
        self.paint_key_data = bytearray()
        self.paint_track_offsets: dict[bytes, int] = {}
        self.paths: dict[str, list[Entry] | bytes] = {}
        self.path_ids: dict[int, tuple[VectorPath | bytes, int]] = {}
        self.materials: dict[str, Entry] = {}
        self.motions: dict[str, Entry] = {}
        self.vector_shapes = bytearray()
        self.vector_draws: list[tuple[Entry, int]] = []
        self.clips = _Definitions[Entry]()
        self.material_clips = _Definitions[Entry]()
        self.band_palettes = _Definitions[list[Entry]]()
        self.layer_stacks = _Definitions[tuple[int, ...]]()
        self.parent_layers: dict[int, tuple[tuple[int, ...], int | None]] = {}
        self.builtin_material_refs: dict[int, int] = {}
        self.layers: list[Entry] = []
        self.motion_layer_data = bytearray()
        self.packed_layer_count = 0
        self.layer_ids: dict[tuple[int, bool], int] = {}
        self.reference_layers: dict[tuple[str, float, float], int] = {}
        self.world_nodes: dict[str, list[Entry] | None] = {}
        self.schedules: dict[_ScheduleKey, int] = {}

        self.animations = _Definitions[Entry]()
        self.declarations: dict[int, tuple[int, int | ProgressCurve] | None] = {}
        self.programs: dict[int, MotionProgram | None] = {}

    def scene(self, draws: list[Entry]) -> Entry:
        definitions = self.definitions()
        instances = b""
        catalog = b""
        if self.vector_shapes:
            catalog, instances, indices = build_vector_shapes(self.vector_shapes, self.shape_draw_data, packed=self.packed)
            for draw, occurrence in self.vector_draws:
                draw["shapeRef"] = indices[occurrence]
            if not self.packed:
                definitions["shapes"] = json.loads(catalog)
        scene: Entry = {"width": self.frames.resolution[0], "height": self.frames.resolution[1],
                        "start": self.start, "end": self.end, "paths": self.paths, "materials": self.materials,
                        "definitions": definitions, "draws": draws}
        if self.packed and catalog:
            scene["vectorShapeData"] = catalog
        if self.paint_key_data:
            scene["paintKeyData"] = bytes(self.paint_key_data)
        if self.motion_layer_data and self.packed:
            scene["motionLayerData"] = bytes(self.motion_layer_data)
        layers = (describe_motion_layers(self.layers, self.motion_layer_data)
                  if self.motion_layer_data and not self.packed else self.layers)
        scene["motionLayers"] = layers
        if instances:
            scene["shapeDrawData"] = instances
        return scene

    def definitions(self) -> Entry:
        return {"animations": self.animations.entries, "shapes": [], "clips": self.clips.entries, "materialClips": self.material_clips.entries,
                "bandPalettes": self.band_palettes.entries, "layerStacks": self.layer_stacks.entries}

    def program(self, animation: StateAnimation) -> MotionProgram | None:
        # The resolver owns every animation until the scene description is finished.
        key = id(animation)
        if key not in self.programs:
            self.programs[key] = _program(animation)
        return self.programs[key]

    def sampled_call(
        self, node: VisualNode, clip: AnimationClip, clips: tuple[AnimationClip, ...],
    ) -> Entry | None:
        start = node.time_origin + clip.start
        end = node.time_origin + clip.end
        first = max(start, node.lifetime.start, self.start)
        stop = min(node.lifetime.end, self.end)
        if first >= stop or (first >= end and not clip.hold):
            return None
        if self.fps is None:
            raise _unsupported(node, "a motion callback without a sampling rate")
        # A captured endpoint is constant. A held composition can still receive
        # a different input from a preceding clip on each subsequent video frame.
        if not clip.compose or not clip.hold:
            stop = max(first, min(end, stop))
        boundaries = (node.time_origin + c.start + b for c in clips for b in (0., c.duration, *c.breakpoints))
        samples = []
        for t in _callback_times(first, stop, self.fps, boundaries):
            state = evaluate_clips(node.state, clips, local_seconds(t, node.time_origin))
            samples.append((t, _pose(state)))
        return {"effect": "SamplePose", "channels": [ch for ch in CHANNELS if ch in clip.animation.channels],
                "start": start, "duration": clip.duration, "hold": clip.hold, "samples": samples}

    def world_graph(self, owner: VisualNode) -> list[Entry] | None:
        if owner.id in self.world_nodes:
            return self.world_nodes[owner.id]
        evaluator = self.frames._evaluator
        order = evaluator._world_order(owner.id)
        for name in order:
            node, _ = evaluator._visual(name)
            ref = node.reference
            if (type(node.state) is not VisualState or type(node).at is not VisualNode.at
                    or ref is not None and (type(ref) is not FollowObject or not ref.channels.issubset(CHANNELS[:5]))
                    or any(isinstance(c.animation, ShaderMotion) or not c.animation.channels.issubset(CHANNELS[:5])
                           or self.program(c.animation) is None for c in node.animations)):
                self.world_nodes[owner.id] = None
                return None
        nodes = []
        for name in order:
            node, parent = evaluator._visual(name)
            entry: Entry = {"layer": self.layer(node), "lifetime": (node.lifetime.start, node.lifetime.end)}
            if parent is not None:
                entry["parent"] = order[parent]
            if isinstance(ref := node.reference, FollowObject):
                entry["follow"] = {"target": order[ref.target], "delay": ref.delay, "offset": _xy(ref.offset),
                                   "opacityFactor": ref.opacity_factor, "channels": [c for c in CHANNELS if c in ref.channels]}
            if points := [node.time_origin + (c.start + b) for c in node.animations for b in c.breakpoints]:
                entry["breakpoints"] = points
            nodes.append(entry)
        self.world_nodes[owner.id] = nodes
        return nodes

    def reference_layer(self, leaf: SceneLeaf, owner: VisualNode) -> int:
        first, stop = max(leaf.start, self.start), min(leaf.end, self.end)
        key = owner.id, first, stop
        if key in self.reference_layers:
            return self.reference_layers[key]
        if self.fps is None:
            raise _unsupported(owner, "an object reference without a sampling rate")
        geometry = CHANNELS[:5]
        assert owner.reference is not None
        for channels in (owner.reference.channels, *(c.animation.channels for c in owner.animations)):
            if unsupported := channels.difference(geometry):
                raise _unsupported(owner, "a referenced pose with channels " + ", ".join(sorted(unsupported)))
        if (nodes := self.world_graph(owner)) is not None:
            index = self.reference_layers[key] = len(self.layers) + self.packed_layer_count
            self.layers.append({"world": {"nodes": nodes, "window": (first, stop), "fps": self.fps}})
            return index
        samples: list[tuple[float, Entry]] = []
        for t in _callback_times(first, stop, self.fps, leaf.evaluator.breakpoints(owner.id, window=(first, stop))):
            if t >= stop:
                break
            try:
                pose = _pose(leaf.evaluator.at(owner.id, t))
            except SceneReferenceError as error:
                raise SceneCompileError(str(error), object_id=error.object_id, origin=error.origin) from error
            if not samples or pose != samples[-1][1]:
                samples.append((t, pose))
        call: Entry = {"effect": "SamplePose", "channels": geometry, "start": first, "duration": stop - first, "samples": samples}
        index = self.reference_layers[key] = self.store_layer(owner.state, [call])
        return index

    def store_layer(self, state: VisualState, calls: list[Entry] | None = None, *, source: int | None = None,
                    timeline: bytes | None = None) -> int:
        index = len(self.layers) + self.packed_layer_count
        if not calls:
            p, k = state.position, state.skew
            xy = (0., 0.) if p == VisualState.position else (p.x, p.y)
            skew = (0., 0.) if k == VisualState.skew else (k.x, k.y)
            fill = state.fill.red << 16 | state.fill.green << 8 | state.fill.blue
            outline = state.outline.red << 16 | state.outline.green << 8 | state.outline.blue
            schedule = source if source is not None else _NO_REF if timeline is None else _NO_REF - 1
            self.motion_layer_data.extend(_LAYER_HEADER.pack(
                len(self.layers), schedule, *xy, state.scale.x, state.scale.y, *skew,
                state.rotation or 0., state.opacity, state.border or 0., fill, outline,
            ))
            if timeline is not None:
                self.motion_layer_data.extend(timeline)
            self.packed_layer_count += 1
            return index
        layer: Entry = {"base": _pose(state), "calls": calls}
        self.layers.append(layer)
        return index

    def authored_timeline(self, node: VisualNode, contour_pen: bool) -> bytes | None:
        records = bytearray(_TIMELINE_HEADER.pack(node.time_origin, len(node.animations)))
        for clip in node.animations:
            animation = clip.animation
            key = id(animation)
            if key not in self.declarations:
                motion = motion_declaration(animation)
                self.declarations[key] = None if motion is None else (self.animations.add(motion[0]), motion[1])
            declaration = self.declarations[key]
            if declaration is None:
                return None
            if not contour_pen and isinstance(animation, (Tween, ShaderMotion)) and "border" in animation.channels:
                raise _unsupported(node, "an animated outline radius")
            motion_ref, rate = declaration
            default_rate = int(isinstance(animation, (Slide, ScalePulse, DriftOut, CurveIn)))
            curve = 0 if rate == default_rate else rate + 1 if isinstance(rate, int) else 8
            flags = curve << 8 | int(clip.compose) | int(not clip.hold) << 1
            offset = animation.progress_offset if isinstance(animation, ShaderMotion) else 0.
            scale = animation.progress_scale if isinstance(animation, ShaderMotion) else 1.
            flags |= int(bool(offset)) << 2 | int(scale != 1.) << 3
            records.extend(_MOTION_CLIP.pack(motion_ref, flags, clip.start, clip.duration))
            if offset:
                records.extend(pack("<d", offset))
            if scale != 1.:
                records.extend(pack("<d", scale))
            if isinstance(rate, ProgressCurve):
                records.extend(pack("<I", len(rate.knots)))
                for t, value in rate.knots:
                    records.extend(pack("<dd", t, value))
        return bytes(records)

    def layer(self, node: VisualNode, *, unit_alpha: bool = False) -> int:
        key = id(node), unit_alpha
        cached = self.layer_ids.get(key)
        if cached is not None:
            return cached
        base = replace(node.state, opacity=1) if unit_alpha else node.state
        contour_pen = isinstance(getattr(node, "shader_paint", None), ContourStroke)
        schedule = node.time_origin, tuple(map(id, node.animations)), contour_pen
        share = type(base) is VisualState
        if share and (source := self.schedules.get(schedule)) is not None:
            index = self.layer_ids[key] = self.store_layer(base, source=source)
            return index
        if share and node.animations and (timeline := self.authored_timeline(node, contour_pen)) is not None:
            index = self.layer_ids[key] = self.store_layer(base, timeline=timeline)
            self.schedules[schedule] = index
            return index
        captured = tuple(sorted((c for c in node.animations if not c.compose), key=lambda c: c.start))
        calls: list[Entry] = []
        native_prefix = share
        ordered = (*captured, *(c for c in node.animations if c.compose))
        for index, clip in enumerate(ordered):
            lowered = self.program(clip.animation)
            if not clip.animation.channels.issubset(CHANNELS):
                raise _unsupported(node, type(clip.animation).__name__)
            if "border" in clip.animation.channels and not contour_pen:
                raise _unsupported(node, "an animated outline radius")
            if lowered is None:
                share = native_prefix = False
                if call := self.sampled_call(node, clip, ordered[:index + 1]):
                    calls.append(call)
                continue
            motion, rate, name, options = lowered
            if name is None:
                name = _name(motion.source, motion.functions)
                self.motions[name] = {"source": motion.source, "functions": motion.functions}
            call: Entry = {"effect": name, "parameters": motion.parameters,
                           "channels": [ch for ch in CHANNELS if ch in motion.channels],
                           "start": node.time_origin + clip.start, "duration": clip.duration}
            if options and name != "Tween":
                call["options"] = options
            if index and not clip.compose:
                if native_prefix:
                    call["captureAtStart"] = True
                else:
                    share = False
                    snapshot = evaluate_clips(base, captured[:index], clip.start)
                    if snapshot == base:
                        call["captureBase"] = True
                    else:
                        call["captured"] = _pose(snapshot)
            # Custom GPU bodies may supply their own Python capture semantics.
            native_prefix &= (
                name in {"Tween", "FadeIn", "FadeOut", "Jump", "ScalePulse", "Slide", "Translation",
                         "Transform", "DriftOut", "CurveIn"}
                or native_capture(motion, lowered[2])
            )
            if not clip.hold:
                call["hold"] = False
            if rate:
                call["curve"] = (("linear", "smooth", "smoother", "easeIn", "easeOut", "easeInOut")[rate]
                                 if isinstance(rate, int) else rate.knots)
            if motion.progress_offset:
                call["progressOffset"] = motion.progress_offset
            if motion.progress_scale != 1:
                call["progressScale"] = motion.progress_scale
            calls.append(call)
        index = self.layer_ids[key] = self.store_layer(base, calls)
        if calls and share:
            self.schedules[schedule] = index
        return index

    def paint_track(self, track: _PaintTrack) -> Entry:
        if not self.packed:
            return {"keys": track.keys}
        data = track._packed
        count = len(data) // 16
        offset = self.paint_track_offsets.get(data)
        if offset is None:
            offset = self.paint_track_offsets[data] = len(self.paint_key_data) // 16
            self.paint_key_data.extend(data)
        return {"trackRange": (offset, count)}

    def lyric_paint(self, effect: _GlowMix | _ScanlineTint | _WipeTint) -> Entry:
        def rgb(color: Color) -> int:
            return color.red << 16 | color.green << 8 | color.blue
        front = self.paint_track(effect.front)
        axis = _xy(effect.axis)
        if isinstance(effect, _GlowMix):
            return {"glowMix": {"front": front, "axis": axis, "origin": effect.origin, "sigma": effect.sigma,
                                "colors": (rgb(effect.before), rgb(effect.after)), "alphas": _xy(effect.alphas)}}
        if isinstance(effect, _WipeTint):
            return {"wipeTint": {"front": front, "axis": axis, "waiting": rgb(effect.waiting), "feather": effect.feather}}
        return {"scanline": {
            "front": front, "inverseScale": self.paint_track(effect.inverse_scale), "axis": axis, "origin": effect.origin,
            "color": rgb(effect.color) if isinstance(effect.color, Color) else _argument(effect.color),
            "width": _argument(effect.width), "softness": _argument(effect.softness), "rows": _xy(effect.rows),
            "strength": _argument(effect.strength), "overlay": effect.overlay,
        }}

    def material_ref(self, clip: MaterialClip) -> int:
        # The resolver retains the source clips. Arbitrary template effects
        # can compute fresh parameters for every attachment.
        effect = clip.effect
        builtin = type(clip) is MaterialClip and type(effect) in (_ScanlineTint, _GlowMix, _WipeTint)
        if builtin and (index := self.builtin_material_refs.get(id(clip))) is not None:
            return index
        name = _name(effect.wgsl, effect.entry_point)
        self.materials[name] = {"wgsl": effect.wgsl, "entry": effect.entry_point}
        declaration: Entry = {
            "program": name,
            "target": clip.target, "start": clip.start,
        }
        if builtin and isinstance(effect, (_ScanlineTint, _GlowMix, _WipeTint)):
            declaration["lyricPaint"] = self.lyric_paint(effect)
        else:
            declaration["arguments"] = [
                self.paint_track(arg) if self.packed and isinstance(arg, _PaintTrack) else _argument(arg)
                for arg in effect._arguments()
            ]
        if clip.duration is not None:
            declaration["duration"] = clip.duration
        index = self.material_clips.add(declaration)
        if builtin:
            self.builtin_material_refs[id(clip)] = index
        return index

    def band(self, orders: tuple[int, ...]) -> Entry | None:
        leaves = self.frames.leaves
        band = match_band(leaves, orders)
        if band is None:
            return None
        first = leaves[band.orders[0]].node
        if leaves[band.orders[0]].referenced or first.shader_paint or first.extrusion or first.material_effects:
            return None
        for clip in first.animations:
            motion = clip.animation
            lowered = self.program(motion)
            if (lowered is None or lowered[2] is None or motion.channels.intersection(("fill", "outline", "border"))
                    or isinstance(motion, ShaderMotion) and not isinstance(motion, _LyricShaderMotion)
                    or isinstance(motion, Tween) and "opacity" in motion.channels):
                return None
        node_fields = _band_fields(type(first))
        state_fields = _band_fields(type(first.state))
        geometry, pose = node_fields(first), state_fields(first.state)
        strips = []
        for i in band.orders:
            node = leaves[i].node
            state = node.state
            if type(node) is not type(first) or type(state) is not type(first.state):
                return None
            if node_fields(node) != geometry or state_fields(state) != pose:
                return None
            strip: Entry = {"color": _rgba(state.fill, state.face_opacity), "outlineColor": _rgba(state.outline, state.face_opacity),
                            "shadowColor": round((1 - state.shadow_opacity) * 255), "opacity": state.opacity}
            if node.material:
                strip["gradient"] = _gradient(node.material)
            strips.append(strip)
        packed: Entry = {"keys": band.keys, "paletteRef": self.band_palettes.add(strips)}
        if isinstance(first.clip, _SweepClip) and first.clip.slope:
            packed["projection"] = (first.clip.slope, first.clip.pivot_y)
        return packed

    def shape(self, leaf: SceneLeaf, s: VisualState) -> Entry | int | None:
        node = leaf.node
        if isinstance(node.shader_paint, ContourStroke):
            draw: Entry = {}
            x, y, width, height = node.shader_paint.bounds
            draw["planes"] = [{"x": x, "y": y, "width": width, "height": height, "solid": True,
                               "kind": 1, "color": _rgba(s.outline, s.face_opacity)}]
        else:
            path = (self.frames._text_outline(node).data if self.packed and isinstance(node, TextObject)
                    else self.frames._coverage_path(node))
            if not path:
                return None
            if id(path) not in self.path_ids:
                path_index = len(self.paths)
                self.paths[str(path_index)] = path if isinstance(path, bytes) else _contours(path)
                self.path_ids[id(path)] = path, path_index
            side = node.extrusion if isinstance(leaf, _ExtrusionSide) else None
            back = side.back_color if side else None
            flags = (int(node.filled) | int(node.scale_border) << 1 | int(_solid_glow(node.material_effects)) << 2
                     | int(s.face_opacity != 1) << 3 | int(side is not None) << 4 | int(back is not None) << 5)
            shape_ref = len(self.vector_shapes) // _VECTOR_SHAPE.size
            self.vector_shapes.extend(_VECTOR_SHAPE.pack(
                self.path_ids[id(path)][1], flags, _rgba(s.fill, s.face_opacity), _rgba(s.outline, s.face_opacity),
                round((1 - s.shadow_opacity) * 255), _rgba(side.color) if side else 0, _rgba(back) if back else 0,
                s.border, s.blur, s.shadow.x, s.shadow.y, s.face_opacity,
                side.offset.x if side else 0, side.offset.y if side else 0,
            ))
            if node.shader_paint is None:
                return shape_ref
            draw = {"shapeRef": shape_ref}
        if node.shader_paint:
            paint = node.shader_paint
            draw["paint"] = {"source": paint.source, "functions": paint.functions,
                             "parameters": paint.parameters, "border": s.border}
        return draw

    def draw(
        self, leaf: SceneLeaf, wipe: Wipe | None = None, band: Entry | None = None, *,
        sample: SampledLeaf | None = None, named_before: int | None = None,
    ) -> Entry | None:
        node = leaf.node
        state = sample.state if sample is not None else node.state
        shape = self.shape(leaf, state)
        if shape is None:
            return None
        active = []
        for c in node.material_effects:
            first = node.time_origin + c.start
            stop = node.lifetime.end if c.duration is None else first + c.duration
            if max(first, self.start) < min(stop, self.end):
                active.append(self.material_ref(c))
        clip = node.clip
        clip_ref = None
        if band is None and sample is None and isinstance(clip, RectangleClip):
            clip_ref = self.clips.add(_rectangle(node, clip, max(leaf.start, self.start), min(leaf.end, self.end), self.fps, packed=self.packed))
        prefix: tuple[int, ...] = ()
        stack = layer = None
        referenced = sample is None and leaf.referenced
        if sample is None and not referenced and (node.animations or any(p.animations for p in leaf.parents)):
            if leaf.parents:
                # The evaluator retains each unique parent throughout export.
                parent_id = id(leaf.parents[-1])
                entry = self.parent_layers.get(parent_id)
                if entry is None:
                    prefix = tuple(self.layer(p) for p in leaf.parents)
                    stack = self.layer_stacks.add(prefix) if self.packed else None
                    self.parent_layers[parent_id] = prefix, stack
                else:
                    prefix, stack = entry
            layer = self.layer(node, unit_alpha=band is not None)
        if (named_before is not None and isinstance(shape, int) and layer is not None
                and not node.material and band is None and wipe is None and not isinstance(clip, _FeatheredWipeClip)
                and (leaf.start, leaf.end) == (node.lifetime.start, node.lifetime.end)
                and not self.frames.group_clips.get(node.id)):
            self.shape_draw_data.extend(_SHAPE_DRAW.pack(
                named_before, shape, layer, _NO_REF if stack is None else stack,
                _NO_REF if clip_ref is None else clip_ref, len(active),
                node.lifetime.start, node.lifetime.end, node.time_origin,
            ))
            if active:
                self.shape_draw_data.extend(pack(f"<{len(active)}I", *active))
            return None
        draw: Entry = {"shapeRef": shape} if isinstance(shape, int) else shape
        if isinstance(occurrence := draw.get("shapeRef"), int):
            self.vector_draws.append((draw, occurrence))
        draw["first"], draw["stop"] = node.lifetime.start, node.lifetime.end
        if sample is not None:
            # Visibility was tested at the exact CPU timestamp. A window that
            # rounds across a birth or death still includes its sampled drawing.
            draw.update(first=min(node.lifetime.start, self.start),
                        stop=max(node.lifetime.end, self.end), clockStart=node.time_origin)
        if node.clock_start is not None:
            draw["clockStart"] = node.clock_start
        if node.material and band is None:
            draw["gradient"] = _gradient(node.material)
        if active:
            draw["materialRefs"] = active
        if band is not None:
            draw["band"] = band
        elif sample is not None and sample.clip is not None:
            rect: Entry = {"bounds": sample.clip.bounds, "space": "local" if sample.clip.local else "screen"}
            if isinstance(clip, _SweepClip) and clip.slope:
                rect["projection"] = clip.slope, clip.pivot_y
            draw["clip"] = rect
        elif clip_ref is not None:
            draw["clipRef"] = clip_ref
        sweep: Entry = {}
        if isinstance(clip, _FeatheredWipeClip):
            sweep = {"width": clip.width, "beforeColor": _rgba(clip.before_fill),
                            "beforeOutlineColor": _rgba(clip.before_outline)}
            if clip.front_color:
                sweep["frontColor"] = _rgba(clip.front_color)
            if clip.before_gradient:
                sweep["beforeGradient"] = _gradient(clip.before_gradient)
        if wipe is not None:
            sweep.update(edge=wipe.edge, beforeColor=_rgba(wipe.before.fill), beforeOutlineColor=_rgba(wipe.before.outline))
            sweep.setdefault("width", 0)
            if wipe.gradient:
                sweep["beforeGradient"] = _gradient(wipe.gradient)
        if sweep:
            draw["sweep"] = sweep
        if referenced:
            # World state through the deepest reference already includes its
            # ancestors. Descendant layers keep their original local clocks.
            owners = (*leaf.parents, node)
            i = max(i for i, n in enumerate(owners) if n.reference is not None)
            draw["layerRefs"] = [self.reference_layer(leaf, owners[i]), *(self.layer(n) for n in owners[i + 1:])]
        elif layer is not None:
            if stack is not None:
                draw["layerStack"] = (stack, layer)
            else:
                draw["layerRefs"] = [*prefix, layer]
        else:
            world = sample.state if sample is not None else leaf.at(leaf.start)
            m = world.transform
            draw["transform"] = (m.a, m.b, m.c, m.d, m.tx, m.ty)
            draw["opacity"] = world.opacity if band is None else prod(p.state.opacity for p in leaf.parents)
        if sample is not None:
            for ancestor in reversed(sample.inherited):
                draw = {"group": {"clip": {"bounds": ancestor.bounds}, "draws": [draw]}}
            return draw
        if (leaf.start, leaf.end) != (node.lifetime.start, node.lifetime.end):
            draw = {"group": {"first": leaf.start, "stop": leaf.end, "draws": [draw]}}
        for parent, rectangle in reversed(self.frames.group_clips.get(node.id, ())):
            draw = {"group": {"first": parent.lifetime.start, "stop": parent.lifetime.end,
                              "clockStart": parent.time_origin, "clip": _rectangle(parent, rectangle, max(leaf.start, self.start), min(leaf.end, self.end), self.fps), "draws": [draw]}}
        return draw


def _export_end(frames: HookDrawResolver, fps: float | None, start: float, duration: float | None) -> float:
    if fps is not None and (isinstance(fps, bool) or not 1 <= fps <= 240):
        raise ValueError("hook fps must be in 1..240")
    end = frames.end if duration is None else start + duration
    if not (isfinite(start) and isfinite(end) and 0 <= start < end <= 1e7 and shader_seconds(start) < shader_seconds(end)):
        raise ValueError("portable Hook needs a nonempty interval within 0..10000000 seconds")
    return end


def describe(frames: HookDrawResolver, fps: float | None, start: float, duration: float | None, *, packed: bool = False) -> Entry:
    frames._ensure_materialized()
    end = _export_end(frames, fps, start, duration)
    output = _SceneDescription(frames, start, end, fps, packed=packed)
    return _describe_orders(output, frames.window_orders(start, end))


def _describe_orders(
    output: _SceneDescription,
    orders: Iterable[int],
    emitted: array[int] | None = None,
    band_ends: array[int] | None = None,
    layer_keys: bytearray | None = None,
    root_indices: dict[int, int] | None = None,
) -> Entry:
    draws = []
    frames = output.frames
    leaves = frames.leaves
    table = leaves if isinstance(leaves, RowPasses) else None
    next_order = 0
    for local, order in enumerate(orders):
        if order < next_order:
            continue
        leaf = leaves[order]
        index = order + 1
        end_index = index
        if band_ends is not None:
            end_index = band_ends[order]
        elif key := band_key(leaf):
            while end_index < len(leaves) and (table.band(end_index) if table is not None else band_key(leaves[end_index])) == key:
                end_index += 1
        band = output.band(tuple(range(order, end_index))) if end_index > index else None
        if band is not None:
            index = end_index
        wipe = None
        if (band is None and index < len(leaves) and isinstance(leaf.node.clip, _LyricPaintClip)
                and (table is None or table.same_root(order, index))):
            wipe = match_wipe(leaf, leaves[index])
        if wipe is not None:
            leaf = leaves[index]
            index += 1
        next_order = index
        before = len(output.shape_draw_data)
        draw = output.draw(leaf, wipe, band, named_before=len(draws) if output.packed else None)
        if draw is not None:
            draws.append(draw)
        if draw is not None or len(output.shape_draw_data) != before:
            if emitted is not None:
                emitted.append(local)
            if layer_keys is not None and root_indices is not None:
                layer = leaf.node.layer + sum(p.layer for p in leaf.parents)
                root_obj = leaf.parents[0] if leaf.parents else leaf.node
                layer_keys.extend(pack("<qI", layer, root_indices[id(root_obj)]))
    return {**output.scene(draws), "sourceFps": output.fps or 0, "motions": output.motions}


def export_frame(frames: HookDrawResolver, path: Path, time: float) -> None:
    from ...portable import _compile_saved_scene
    from .resources import write_packed_resources

    frames._ensure_materialized()

    if not isfinite(time) or not 0 <= time < 1e7:
        raise ValueError("live frame time must be within 0..10000000 seconds")
    start = shader_seconds(time)
    if start >= 1e7:
        raise ValueError("live frame rounds outside the shader clock")
    end = max(1.175494351e-38, next_shader_second(start))
    output = _SceneDescription(frames, start, end, None, packed=True)
    samples = {i: sample for i in frames.active_orders(time)
               if (sample := frames.sample_leaf(frames.leaves[i], time)) is not None}
    try:
        draws = [draw for sample in samples.values() if (draw := output.draw(sample.leaf, sample=sample)) is not None]
        packed = _compile_saved_scene(output.scene(draws), resources=True)
    except ValueError:
        from .export import export_sampled_resources

        export_sampled_resources(frames, path, HookClock(start, end), time, samples)
        return
    write_packed_resources(path, packed, sample=time)


def _write_hook(path: Path, payload: bytes) -> None:
    from ..._core import write_scene_hook

    with NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temporary = Path(out.name)
        try:
            write_scene_hook(payload, out.fileno())
            out.close()
            temporary.replace(path)
        finally:
            out.close()
            temporary.unlink(missing_ok=True)


def export(
    frames: HookDrawResolver, path: Path, start: float, duration: float | None, *,
    fps: float | None = None, source_fps: float | None = None, max_bytes: int | None = None,
    overlay: bool = False, resources: bool = False,
) -> None:
    from ..._core import HookByteLimit, export_draws
    from ...portable import _layered_fragment_payload, _scene_payload
    from .export import export_continuous_hook
    from .fragments import lower_rows
    from .planned import build_planned_payload

    if max_bytes is not None and (type(max_bytes) is not int or max_bytes < 1):
        raise ValueError("Hook byte budget must be a positive integer")
    if source_fps is not None and (not isfinite(source_fps) or not 0 < source_fps <= 1e6):
        raise ValueError("source_fps must be a positive finite video rate")
    try:
        end = _export_end(frames, fps, start, duration)
        settings: Entry = {"overlay": overlay, "sourceFps": source_fps or fps or 0}
        if max_bytes is not None:
            settings["maxBytes"] = max_bytes
        active_planned = [
            entry for entry in frames._planned_rows
            if entry[1].lifetime.start < end and entry[1].lifetime.end > start
        ]
        if active_planned:
            planned_bytes = build_planned_payload(frames, active_planned, start, end, settings)
            orders = frames.window_orders(start, end)
            if orders:
                layer_keys = bytearray()
                output = _SceneDescription(frames, start, end, fps, packed=True)
                scene = _describe_orders(
                    output, orders, layer_keys=layer_keys, root_indices=frames._root_indices,
                )
                scene.update(settings)
                if layer_keys:
                    mat_bytes = _scene_payload(scene)
                    payload = _layered_fragment_payload([mat_bytes, planned_bytes], [bytes(layer_keys), None])
                else:
                    payload = planned_bytes
            else:
                payload = planned_bytes
        else:
            payload = lower_rows(frames, start, end, fps, settings)
            if payload is None:
                output = _SceneDescription(frames, start, end, fps, packed=True)
                scene = _describe_orders(output, frames.window_orders(start, end))
                scene.update(settings)
                payload = _scene_payload(scene)
        if not resources:
            _write_hook(path, payload)
            return
        result = export_draws(payload, (), resources=True)
    except HookByteLimit as error:
        raise ValueError(f"Hook byte budget exceeded (limit {max_bytes} bytes)") from error
    except ValueError:
        # The prepared renderer supports host-specific drawing and supplies the
        # originating Scene object for native paint, geometry and budget errors.
        frames._ensure_materialized()
        export_continuous_hook(frames, path, start, duration, resources=resources, source_fps=source_fps or fps,
                               callback_fps=fps, max_bytes=max_bytes, overlay=overlay)
        return
    from .resources import write_packed_resources

    write_packed_resources(path, result)
