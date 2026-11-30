"""Bind a Rust row paint plan back to its editable ink and material objects."""

from collections.abc import Iterable

from .. import _core
from .._scene_records import edit_record
from ..paint_fields import MaterialClip
from ..scene import RectangleClip, RectangleKeyframes, TextObject


class GlyphPaintEdits:
    def __init__(self) -> None:
        self._nodes: list[TextObject] = []
        self._slots: dict[str, int] = {}
        self._inks: list[tuple[int | None, float]] = []
        self._masks: list[RectangleKeyframes] = []
        self._mask_ids: dict[int, int] = {}
        self._materials: list[MaterialClip] = []
        self._edits: list[dict[str, object]] = []
        self._replacements: dict[str, TextObject] = {}

    def _slot(self, node: TextObject) -> int:
        slot = self._slots.get(node.id)
        if slot is None:
            slot = self._slots[node.id] = len(self._nodes)
            self._nodes.append(node)
            self._inks.append((None, 0.))
        return slot

    def scale(self, nodes: Iterable[TextObject]) -> None:
        self._edits.append({"scale": [self._slot(node) for node in nodes]})

    def release(self, time: float, nodes: Iterable[TextObject]) -> None:
        slots = []
        for node in nodes:
            if not isinstance(node.clip, RectangleClip) or not isinstance(node.clip.deform, RectangleKeyframes):
                continue
            mask = node.clip.deform
            index = self._mask_ids.setdefault(id(mask), len(self._masks))
            if index == len(self._masks):
                self._masks.append(mask)
            slot = self._slot(node)
            self._inks[slot] = (index, node.time_origin)
            slots.append(slot)
        if slots:
            self._edits.append({"release": (time, slots)})

    def tint(self, effect: MaterialClip, nodes: tuple[TextObject, TextObject]) -> None:
        slots = []
        for node in nodes:
            node = self._replacements.get(node.id, node)
            # Custom node constructors, references and clock callbacks may
            # observe each attachment while the effect is being authored.
            if not node._plain_ink():
                self._replacements[node.id] = edit_record(node, material_effects=(*node.material_effects, effect))
            else:
                slots.append(self._slot(node))
        if slots:
            self._edits.append({"tint": (len(self._materials), slots)})
            self._materials.append(effect)

    def substitute(self, node: TextObject) -> None:
        self._replacements[node.id] = node
        if (slot := self._slots.get(node.id)) is not None:
            self._edits.append({"clearTints": [slot]})
            self._nodes[slot] = node

    def apply(self) -> dict[str, TextObject]:
        if not self._edits:
            return self._replacements
        changes, releases = _core.glyph_paint_edits(self._inks, self._edits)
        tracks = [RectangleKeyframes._from_records(keys) for keys in _core.release_rectangles(
            (self._masks[source]._packed_keys, origin, times) for source, origin, times in releases)]
        for slot, scaled, mask, tints in changes:
            node = self._nodes[slot]
            clip = node.clip
            if mask is not None:
                assert isinstance(clip, RectangleClip)
                clip = edit_record(clip, deform=tracks[mask])
            if mask is None and not tints and (not scaled or node.scale_border):
                continue
            materials = (*node.material_effects, *(self._materials[t] for t in tints)) if tints else node.material_effects
            self._replacements[node.id] = node._with_ink(clip, True if scaled else node.scale_border, materials)
        return self._replacements
