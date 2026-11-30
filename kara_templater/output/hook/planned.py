"""Serialize untouched planned karaoke rows for direct Rust Hook compilation."""

from __future__ import annotations

import json
from collections.abc import Callable
from math import radians, tan
from struct import pack
from typing import TYPE_CHECKING

from ..._core import TimingUnit
from ..._karaoke_motion import RowSlide, _LyricShaderMotion
from ...composition import Color, Glow, SecondaryOutline
from ...easing import ProgressCurve
from ...lyrics.highlights import (
    _ITALIC_SWEEP_ANGLE,
    _sweep_axis,
    _tilted_sweep_bounds,
    _TimingHighlights,
)
from ...lyrics.materials import _GlowMix, _ScanlineTint
from ...paint_fields import LinearGradient, PaintInput
from ...parameters import _width
from ...scene import ObjectGroup, TextObject
from ...scene_animation import ScalePulse, ShaderMotion, StatePatch, VisualState
from ...text.layout import TextLayout
from .composed_motion import AuthoredMotion, motion_declaration

if TYPE_CHECKING:
    from ...karaoke_effects import _HighlightPulse
    from ...lyric_line import LyricLine
    from ...lyrics._planned_rows import _PlannedRow
    from .draws import HookDrawResolver

try:
    import orjson
except ImportError:
    orjson = None

_CURVE_NAMES = ("linear", "smooth", "smoother", "easeIn", "easeOut", "easeInOut")


def _rgb24(c: Color) -> int:
    return c.red << 16 | c.green << 8 | c.blue


def _rgba32(c: Color, opacity: float = 1.0) -> int:
    return c.red << 24 | c.green << 16 | c.blue << 8 | round((1.0 - opacity) * 255)


def _gradient_dict(g: LinearGradient) -> dict[str, object]:
    result: dict[str, object] = {"axis": g.axis, "space": g.space}
    for name, ramp in (("fill", g.fill), ("outline", g.outline)):
        if ramp:
            result[name] = [(s.position, (s.color.red, s.color.green, s.color.blue)) for s in ramp.stops]
    return result


def _glow_dict(g: Glow | None) -> dict[str, object] | None:
    if g is None:
        return None
    return {"color": _rgb24(g.color), "border": g.border, "blur": g.blur, "opacity": g.opacity}


def _rim_dict(r: SecondaryOutline | None) -> dict[str, object] | None:
    if r is None:
        return None
    return {"color": _rgb24(r.color), "width": r.width}


def _brush_dict(state: VisualState, patch: StatePatch | None = None) -> dict[str, object]:
    if patch is not None:
        fill = patch.fill if patch.fill is not None else state.fill
        outline = patch.outline if patch.outline is not None else state.outline
        border = patch.border if patch.border is not None else state.border
        blur = patch.blur if patch.blur is not None else state.blur
        shadow = patch.shadow if patch.shadow is not None else state.shadow
        opacity = patch.opacity if patch.opacity is not None else state.opacity
        face_opacity = patch.face_opacity if patch.face_opacity is not None else state.face_opacity
    else:
        fill, outline = state.fill, state.outline
        border, blur, shadow = state.border, state.blur, state.shadow
        opacity, face_opacity = state.opacity, state.face_opacity
    d: dict[str, object] = {
        "fill": _rgb24(fill),
        "outline": _rgb24(outline),
        "border": border,
        "blur": blur,
        "shadow": (shadow.x, shadow.y),
    }
    if opacity != 1.0:
        d["opacity"] = opacity
    if face_opacity != 1.0:
        d["faceOpacity"] = face_opacity
    if state.shadow_opacity != 1.0:
        d["shadowOpacity"] = state.shadow_opacity
    return d


def _compatible_brushes(a: LinearGradient | None, b: LinearGradient | None) -> bool:
    if a is None and b is None:
        return True
    axes: set[tuple[str, str]] = set()
    fill_stops: set[float] = set()
    outline_stops: set[float] = set()
    for field in (a, b):
        if field is None:
            continue
        axes.add((field.axis, field.space))
        if field.fill:
            fill_stops.update(s.position for s in field.fill.stops)
        if field.outline:
            outline_stops.update(s.position for s in field.outline.stops)
    return len(axes) <= 1 and max(len(fill_stops), len(outline_stops)) <= 16


def _valid_gradient(g: object) -> bool:
    if g is None:
        return True
    if not isinstance(g, LinearGradient):
        return False
    return not any(r is not None and len(r.stops) > 16 for r in (g.fill, g.outline))


def is_planned_eligible(planned: _PlannedRow, motion_decls: dict[int, AuthoredMotion] | None = None) -> bool:
    """Return whether a planned built-in row can lower directly in Rust."""
    if planned.track.extrusion is not None:
        return False
    unplaced = planned.unplaced
    if unplaced.layout._vertical or not (-(1 << 63) <= unplaced.layer < (1 << 63)):
        return False
    paint = planned.paint
    effect = paint.effect
    if (
        effect._adjustable_scanline_geometry
        or isinstance(effect.scanline_color, PaintInput)
        or isinstance(effect.scanline_strength, PaintInput)
        or not isinstance(paint.highlighter.highlights, _TimingHighlights)
    ):
        return False
    layout = unplaced.layout
    if any(type(item.object) is not TextObject for item in layout.body.characters):
        return False
    if any(type(item.object) is not TextObject for ruby in layout.ruby for item in ruby.layout.characters):
        return False
    for _, _, _, _, chosen, before_mat, _ in paint.prepared.glyphs:
        if len(chosen) != 1 or chosen[0].passes[-1].round != 0:
            return False
        if not _valid_gradient(before_mat) or not _valid_gradient(chosen[0].material):
            return False
    fit = planned.fit
    for binding in planned.bindings:
        motion = binding.animation
        if isinstance(motion, RowSlide):
            motion = motion.for_row(fit.row)
        if isinstance(motion, ShaderMotion) and not isinstance(motion, _LyricShaderMotion):
            return False
        decl = motion_declaration(motion)
        if decl is None:
            return False
        if motion_decls is not None:
            motion_decls[id(binding.animation)] = decl
        if (
            fit.adaptive
            and binding.fit_end == "before_exit"
            and isinstance(binding.at, (int, float))
            and isinstance(motion, ScalePulse)
        ):
            room = max(fit.timing_end, fit.release_end) - binding.at - binding.offset
            if room < binding.duration:
                return False
    return True


def _hard_rim_border(
    rim: SecondaryOutline | None, glow: Glow | None, primary: float, opacity: float,
) -> float:
    if rim is not None and rim.width > 0 and opacity > 0:
        return primary + rim.width
    if glow is not None and glow.blur == 0 and glow.border > primary and glow.opacity * opacity > 0:
        return glow.border
    return primary


def _serialize_row(
    root_index: int,
    root: LyricLine,
    planned: _PlannedRow,
    intern_path: Callable[[TextObject], int | None],
    intern_motion: Callable[[object, int | None], tuple[int, int | ProgressCurve]],
) -> dict[str, object]:
    unplaced = planned.unplaced
    paint = planned.paint
    effect = paint.effect
    ornaments = paint.ornaments
    highlighter = paint.highlighter
    layout = unplaced.layout
    timing_hl = highlighter.highlights
    assert isinstance(timing_hl, _TimingHighlights)

    drawing_by_id = {t.node_id: item for item in paint.prepared.glyphs for t in (item[0],)}
    body_pos_by_start = {g.start: i for i, g in enumerate(layout.body.characters)}
    body_idx_by_id = {g.object.id: i for i, g in enumerate(layout.body.characters)}
    body_node_by_idx = [g.object for g in layout.body.characters]
    ruby_host_by_id: dict[str, int] = {}
    for ruby in layout.ruby:
        host_idx = body_pos_by_start[ruby.body_start]
        for item in ruby.layout.characters:
            ruby_host_by_id[item.object.id] = host_idx

    has_scanline = "scanline" in effect.highlight
    transformed_band = effect.highlight in {"utopia_scanline", "zoom_pulse_scanline"}
    band_width_cfg, band_softness_cfg = (
        effect._scanline_dimensions(layout.script_height) if has_scanline else (16.0, 8.0)
    )
    assert not isinstance(band_width_cfg, PaintInput) and not isinstance(band_softness_cfg, PaintInput)
    scanline_units: list[dict[str, object]] = []
    scanline_row_clocks: list[TimingUnit] = []
    if has_scanline:
        scanline_row_clocks, _ = layout._timing_highlights(
            wipe=True, reading_units=effect.ruby_reading_units, reverse=effect.reverse_wipe,
        )
        for unit, clock in zip(layout.lyrics.units, scanline_row_clocks, strict=True):
            text = layout.body.source.text[unit.start:unit.end]
            parts = clock["parts"]
            scanline_units.append({
                "active": bool(text.strip()) or any(b > a for a, b, _, _ in parts),
                "reading_only": (
                    effect.ruby_scanline == "reading"
                    and all(s.ruby for s in unit.segments)
                    and any(s.ruby and s.ruby.source.text.strip() for s in unit.segments)
                ),
                "end": unit.segments[-1].timing.end if unit.segments else 0.0,
            })

    explicit_tilt = tan(radians(highlighter.sweep_angle or 0.0))
    italic_tilt = tan(radians(_ITALIC_SWEEP_ANGLE))

    units_list = layout.lyrics.units
    if type(layout.body).range_bounds is TextLayout.range_bounds:
        unit_boxes = layout.body._measure_ranges(tuple((u.start, u.end, 0.0, None) for u in units_list))
    else:
        unit_boxes = tuple(layout.body.range_bounds(u.start, u.end) for u in units_list)

    groups: list[dict[str, object]] = []
    glyphs_out: list[dict[str, object]] = []
    slot_by_id: dict[str, int] = {}

    def add_glyph(node: TextObject, group_idx: int | None) -> None:
        slot = len(glyphs_out)
        slot_by_id[node.id] = slot
        drawing = drawing_by_id.get(node.id)
        is_ws = not node.text.strip()
        path_ref = intern_path(node)
        if drawing is None:
            is_reading = node.id in ruby_host_by_id
            host = ruby_host_by_id[node.id] if is_reading else body_idx_by_id[node.id]
            base_brush = _brush_dict(node.state, highlighter.base_paint)
            entry_un: dict[str, object] = {
                "group": group_idx,
                "path": path_ref,
                "unit": 0,
                "host": host,
                "position": (node.state.position.x, node.state.position.y),
                "linePen": (node.state.position.x, node.state.position.y),
                "basePaint": base_brush,
                "afterPaint": base_brush,
                "bodyAxis": (0.0, 0.0),
                "drawAxis": (0.0, 0.0),
                "passes": [],
            }
            if is_ws:
                entry_un["isWhitespace"] = True
            if is_reading:
                entry_un["reading"] = True
            if node.layer:
                entry_un["layer"] = node.layer
            if node.state.scale.x != 1.0 or node.state.scale.y != 1.0:
                entry_un["scale"] = (node.state.scale.x, node.state.scale.y)
            if node.state.skew.x or node.state.skew.y:
                entry_un["skew"] = (node.state.skew.x, node.state.skew.y)
            if node.state.rotation:
                entry_un["rotation"] = node.state.rotation
            glyphs_out.append(entry_un)
            return

        target, character, unit_index, box, chosen, before_material, base_glow = drawing
        highlight = chosen[0]
        is_reading = target.role == "ruby"
        host = ruby_host_by_id[node.id] if is_reading else body_idx_by_id[node.id]

        unit = units_list[unit_index]
        body_box = unit_boxes[unit_index]
        body_axis = _sweep_axis(body_box, False)
        draw_axis = _sweep_axis(box, False)
        has_hl = bool(body_axis.width and draw_axis.width)
        scale = character.layout_scale
        assert scale is not None
        pen = character.object.state.position
        tilt = 0.0
        if timing_hl.wipe:
            tilt = explicit_tilt
            if highlighter.sweep_angle is None and character._italic:
                tilt = italic_tilt
        slope = tilt * scale.y / scale.x
        pivot_y = target.center.y if slope else 0.0
        tilted_box = None
        if slope:
            tilted_box = _tilted_sweep_bounds(
                box, character, slope, pivot_y,
                single=unit.start == character.start and unit.end == character.end,
            )
            draw_axis = _sweep_axis(tilted_box, False)
        feather = paint.widths[character.object.font_size] / scale.x
        base_brush = _brush_dict(node.state, highlighter.base_paint)
        after_brush = _brush_dict(node.state, highlight.paint)
        after_glow = highlight.glow
        assert not callable(after_glow)
        after_material = highlight.material
        assert after_material is None or isinstance(after_material, LinearGradient)

        passes = [(p.time.start, p.time.end, p._edges(p.region)[1]) for p in highlight.passes]
        pass_reverse = bool(highlight.passes[0].reverse)

        entry: dict[str, object] = {
            "group": group_idx,
            "path": path_ref,
            "unit": unit_index,
            "host": host,
            "position": (node.state.position.x, node.state.position.y),
            "linePen": (pen.x, pen.y),
            "basePaint": base_brush,
            "afterPaint": after_brush,
            "bodyAxis": (body_axis.left, body_axis.width),
            "drawAxis": (draw_axis.left, draw_axis.right),
            "passes": passes,
        }
        if is_ws:
            entry["isWhitespace"] = True
        if is_reading:
            entry["reading"] = True
        if node.layer:
            entry["layer"] = node.layer
        if scale.x != 1.0 or scale.y != 1.0:
            entry["scale"] = (scale.x, scale.y)
        if node.state.skew.x or node.state.skew.y:
            entry["skew"] = (node.state.skew.x, node.state.skew.y)
        if node.state.rotation:
            entry["rotation"] = node.state.rotation
        if base_glow is not None:
            entry["baseGlow"] = _glow_dict(base_glow)
        if after_glow is not None:
            entry["afterGlow"] = _glow_dict(after_glow)
        if before_material is not None:
            entry["beforeMaterial"] = _gradient_dict(before_material)
        if after_material is not None:
            entry["afterMaterial"] = _gradient_dict(after_material)
        if _compatible_brushes(after_material, before_material):
            entry["faceCompatible"] = True
        if slope:
            entry["slope"] = slope
            entry["pivotY"] = pivot_y
        if tilt:
            entry["tilt"] = tilt
        if feather:
            entry["feather"] = feather
        if pass_reverse:
            entry["passReverse"] = True
        if target.delay:
            entry["delay"] = target.delay
        if has_hl:
            entry["hasHighlight"] = True
        if ornaments.entry in ("glow_in", "stretch_in") or ornaments.exit in ("glow_out", "stretch_out"):
            entry["emSize"] = target.em_size or node.font_size
            entry["center"] = (target.center.x, target.center.y)

        if has_scanline:
            if is_reading and transformed_band:
                adv = character._font_advance
                sl_box = type(box)(
                    pen.x, box.top, box.width if adv is None else adv, box.height,
                )
                if slope:
                    sl_box = _tilted_sweep_bounds(sl_box, character, slope, pivot_y, single=False)
            elif slope:
                if not is_reading:
                    assert tilted_box is not None
                    sl_box = tilted_box
                else:
                    sl_box = _tilted_sweep_bounds(box, character, slope, pivot_y, single=False)
            else:
                sl_box = box
            if is_reading:
                note = target._reading_span or target.timing[0]
                sl_parts: list[tuple[float, float, float, float]] = [(note.start, note.end, 0.0, 1.0)]
            else:
                sl_parts = scanline_row_clocks[unit_index]["parts"]
            sl_notes = [(s.start, s.end) for s in target._visual_timing()]
            ink = character.ink_bounds or character.bounds
            entry["scanlineAxis"] = (sl_box.left, sl_box.width)
            entry["scanlineParts"] = sl_parts
            entry["scanlineNotes"] = sl_notes
            entry["inkBounds"] = (ink.left, ink.top, ink.width, ink.height)
            entry["cellTop"] = character.bounds.top
            if not is_ws:
                entry["scanlineWidth"] = _width(
                    band_width_cfg, node.font_size, layout.script_height, f"{node.id}: scanline_width",
                )
                entry["scanlineSoftness"] = _width(
                    band_softness_cfg, node.font_size, layout.script_height, f"{node.id}: scanline_softness",
                )
            if is_reading:
                host_node = body_node_by_idx[host]
                hb = host_node.state.border
                h_draw = drawing_by_id.get(host_node.id)
                h_bg = h_draw[6] if h_draw else None
                h_ag = h_draw[4][0].glow if h_draw and h_draw[4] else None
                assert not callable(h_ag)
                h_base_op = (
                    highlighter.base_paint.opacity
                    if highlighter.base_paint.opacity is not None else host_node.state.opacity
                )
                h_after_op = (
                    h_draw[4][0].paint.opacity
                    if h_draw and h_draw[4] and h_draw[4][0].paint.opacity is not None
                    else host_node.state.opacity
                )
                entry["hostPens"] = (
                    hb,
                    _hard_rim_border(effect.after_secondary_outline or effect.secondary_outline, h_ag, hb, h_after_op),
                    _hard_rim_border(effect.secondary_outline, h_bg, hb, h_base_op),
                )
            raw_pulses: tuple[_HighlightPulse, ...] = paint.pulses.get(node.id, ())
            if raw_pulses:
                entry["pulses"] = [p.band_parameters() for p in raw_pulses]
        glyphs_out.append(entry)

    for child in unplaced.children:
        if isinstance(child, ObjectGroup):
            gi = len(groups)
            groups.append({
                "position": (child.state.position.x, child.state.position.y),
                "layer": child.layer,
            })
            for sub in child.children:
                assert isinstance(sub, TextObject)
                add_glyph(sub, gi)
        else:
            assert isinstance(child, TextObject)
            add_glyph(child, None)

    fit = planned.fit
    rules_out: list[dict[str, object]] = []
    for binding in planned.bindings:
        nid = binding.target.node_id
        if nid == unplaced.id:
            target_slot = -1
        else:
            target_slot = slot_by_id.get(nid, -2)
            if target_slot < 0:
                continue
        motion = binding.animation
        motion_ref, rate = intern_motion(motion, fit.row)
        at = binding.at
        if at == "enter":
            anchor_kind, at_val = 1, 0.0
        elif at == "exit":
            anchor_kind, at_val = 2, 0.0
        else:
            anchor_kind, at_val = 0, float(at)
        fit_end = 1 if binding.fit_end == "before_exit" else 2 if binding.fit_end == "display" else 0
        rule_entry: dict[str, object] = {
            "target": target_slot,
            "motionRef": motion_ref,
            "anchorKind": anchor_kind,
            "at": at_val,
            "duration": binding.duration,
            "offset": binding.offset,
            "hold": binding.hold,
            "compose": binding.compose,
            "fitEnd": fit_end,
            "curve": _CURVE_NAMES[rate] if isinstance(rate, int) else rate.knots,
        }
        if isinstance(motion, ShaderMotion):
            if motion.progress_offset:
                rule_entry["progressOffset"] = motion.progress_offset
            if motion.progress_scale != 1.0:
                rule_entry["progressScale"] = motion.progress_scale
        rules_out.append(rule_entry)

    shine_color = effect.shine or effect.after_fill or Color(255, 255, 255)
    scanline_color = effect.scanline_color if isinstance(effect.scanline_color, Color) else shine_color
    strength = float(effect.scanline_strength) if not isinstance(effect.scanline_strength, PaintInput) else 1.0
    return {
        "rootIndex": root_index,
        "baseLayer": root.layer,
        "display": (root.lifetime.start, root.lifetime.end),
        "unplacedStart": unplaced.lifetime.start,
        "timeOrigin": root.time_origin,
        "position": (root.state.position.x, root.state.position.y),
        "fit": {
            "scales": (fit.enter, fit.exit),
            "displayEnd": fit.display_end,
            "releaseEnd": fit.release_end,
            "timingEnd": fit.timing_end,
            "adaptive": fit.adaptive,
        },
        "entry": (effect.entry, ornaments.entry_duration * planned.entry_scale),
        "exit": (effect.exit, ornaments.exit_duration * planned.exit_scale),
        "stagger": effect.stagger,
        "exitIndividual": effect.exit_unit == "character",
        "reverseWipe": effect.reverse_wipe,
        "transformedBand": transformed_band,
        "hasScanline": has_scanline,
        "scanlineColor": _rgb24(scanline_color),
        "scanlineStrength": strength,
        "scanlineShader": effect._shader_scanline,
        "blendGlow": highlighter.blend_glow,
        "edgeDuration": highlighter.edge_duration,
        "shine": _rgb24(shine_color),
        "frontColor": _rgba32(effect.front_color) if effect.front_color is not None else None,
        "secondaryOutline": _rim_dict(effect.secondary_outline),
        "afterSecondaryOutline": _rim_dict(effect.after_secondary_outline),
        "timingResume": paint.timing_resume,
        "groups": groups,
        "units": scanline_units,
        "glyphs": glyphs_out,
        "rules": rules_out,
    }


def build_planned_payload(
    frames: HookDrawResolver,
    rows: list[tuple[int, LyricLine, _PlannedRow]],
    start: float,
    end: float,
    settings: dict[str, object],
) -> bytes:
    """Pack untouched planned rows into a KPR1 fragment for direct Rust compilation."""
    from .portable import _Definitions, _name

    paths: list[bytes] = []
    path_index: dict[bytes, int] = {}
    animations = _Definitions[dict[str, object]]()
    decl_cache: dict[int, tuple[int, int | ProgressCurve]] = {}

    def intern_path(node: TextObject) -> int | None:
        data = frames._text_outline(node).data
        if not data:
            return None
        idx = path_index.get(data)
        if idx is None:
            idx = path_index[data] = len(paths)
            paths.append(data)
        return idx

    motion_decls = frames._motion_decls

    def intern_motion(motion: object, row: int | None) -> tuple[int, int | ProgressCurve]:
        key = id(motion)
        cached = decl_cache.get(key)
        if cached is not None:
            return cached
        decl = motion_decls.get(key)
        if decl is None:
            if isinstance(motion, RowSlide):
                motion = motion.for_row(row)
            decl = motion_declaration(motion)  # ty: ignore[invalid-argument-type]
        assert decl is not None
        ref = animations.add(decl[0])
        res = (ref, decl[1])
        decl_cache[key] = res
        return res

    row_entries = [
        _serialize_row(root_index, root, planned, intern_path, intern_motion)
        for root_index, root, planned in rows
    ]

    bundle: dict[str, object] = {
        "width": frames.resolution[0],
        "height": frames.resolution[1],
        "start": start,
        "end": end,
        "sourceFps": settings.get("sourceFps", 0),
        "overlay": settings.get("overlay", False),
        "pathLengths": [len(p) for p in paths],
        "animations": animations.entries,
        "glowMixProgram": _name(_GlowMix.wgsl, _GlowMix.entry_point),
        "scanlineProgram": _name(_ScanlineTint.wgsl, _ScanlineTint.entry_point),
        "rows": row_entries,
    }
    if "maxBytes" in settings:
        bundle["maxBytes"] = settings["maxBytes"]
    if orjson is not None:
        header = orjson.dumps(bundle)
    else:
        header = json.dumps(bundle, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    return b"".join((b"KPR1", pack("<I", len(header)), header, *paths))
