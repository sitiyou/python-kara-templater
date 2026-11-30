"""Attach fitted row animation clips to immutable glyphs on their original clocks."""
from struct import Struct, pack

from .. import _core
from .._karaoke_motion import _LyricShaderMotion
from ..scene import RectangleClip, RectangleKeyframes, SceneObject, TextObject
from ..scene_animation import (
    AnimationClip,
    CurveIn,
    DriftOut,
    FadeIn,
    FadeOut,
    Jump,
    ScalePulse,
    ShaderMotion,
    Slide,
    StateFunction,
    StatePatch,
    Transform,
    Tween,
    _clip_record,
    _native_scalar,
)

_NODE = Struct("<ddII")
_MOTIONS = frozenset((Transform, Slide, FadeIn, FadeOut, Jump, ScalePulse, DriftOut, CurveIn))
_FUNCTIONS = frozenset((StateFunction, ShaderMotion, _LyricShaderMotion))
type BoundTimeline = tuple[tuple[AnimationClip, ...], int]


def _fixed_clock(clip: AnimationClip) -> bool:
    if type(clip) is not AnimationClip or not _native_scalar(clip.start) or not _native_scalar(clip.duration):
        return False
    motion = clip.animation
    return (type(motion) in _MOTIONS or type(motion) is Tween and type(motion.target) is StatePatch
            or type(motion) in _FUNCTIONS and type(motion.channels) is frozenset)


def bind_text_timelines(nodes: tuple[SceneObject, ...], additions: dict[str, tuple[AnimationClip, ...]]) -> dict[int, BoundTimeline]:
    """Share clip tuples across glyph paint aliases. Extensions keep their own constructors."""
    clips: list[AnimationClip] = []
    slots: dict[int, int] = {}
    catalog = bytearray()
    rows = bytearray()
    row_count = 0
    requests: dict[tuple[int, int, float, float], int] = {}
    selected: dict[int, int] = {}
    for node in nodes:
        if (type(node) is not TextObject or node.reference is not None or not (extra := additions.get(node.id))
                or not _native_scalar(node.time_origin) or not _native_scalar(node.lifetime.end)):
            continue
        if node.clip is not None and (not isinstance(node.clip, RectangleClip)
                                      or node.clip.deform is not None and type(node.clip.deform) is not RectangleKeyframes):
            continue
        request = (id(node.animations), id(extra), node.time_origin, node.lifetime.end)
        previous = requests.get(request)
        if previous is not None:
            if previous >= 0:
                selected[id(node)] = previous
            continue
        indices = []
        for clip in (*node.animations, *extra):
            key = id(clip)
            slot = slots.get(key)
            if slot is None:
                if _fixed_clock(clip):
                    slot = len(clips)
                    catalog.extend(_clip_record(clip, True))
                    clips.append(clip)
                else:
                    slot = -1
                slots[key] = slot
            if slot < 0:
                requests[request] = -1
                break
            indices.append(slot)
        else:
            selected[id(node)] = requests[request] = row_count
            row_count += 1
            rows.extend(_NODE.pack(node.time_origin, node.lifetime.end, 0, len(indices)))
            rows.extend(pack(f"<{len(indices)}I", *indices))
    if not selected:
        return {}
    definitions, assignments = _core.bind_visual_timelines(bytes(catalog), bytes(rows))
    timelines = [tuple(clips[i] for i in indices) for indices in definitions]
    results = [(timelines[slot], status) for slot, status in assignments]
    return {node: results[i] for node, i in selected.items()}
