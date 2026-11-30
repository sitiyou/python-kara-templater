"""Lyric streams bind targets, display and layout into the shared Scene model."""

from __future__ import annotations

from array import array
from collections.abc import Callable, Iterable, Mapping
from copy import copy, deepcopy
from dataclasses import dataclass, field, replace
from functools import cache, cached_property, partial
from typing import Literal
from urllib.parse import quote
from warnings import warn

from .. import _core
from .._source_records import (
    generated_prefix,
    strip_generated_records,
    write_source_marker,
)
from ..appearance import _EMPTY_THEME, KaraokeTheme, PaintPair
from ..ass import Document, Line, Record, Style, _wire_record
from ..composition import Glow
from ..cues import (
    CueContent,
    CueContext,
    CueFactory,
    CuePreset,
    _rect,
    _validate_bpm,
    bind_lyric_cues,
)
from ..document_lyrics import DocumentLyrics, parse_document_lyrics
from ..document_text import (
    CueMarker,
    DocumentText,
    TextAppearance,
    _bound_view,
    _soft_break,
)
from ..geometry import Box, Vec2, finite
from ..karaoke_effects import KaraokeEffects
from ..lyric_line import LyricLine, LyricRule, _LyricBinding, _RuleFit
from ..lyric_particles import LyricParticles
from ..paint_fields import Extrusion
from ..scene import Lifetime, ObjectGroup, Scene, SceneObject
from ..scene_animation import (
    TimeSpan,
)
from ..sources import EventOrigin, SourceRef
from ..text.layout import TextLayout
from .highlights import LyricGradient, LyricHighlights, _style_material
from .layout import (
    LyricLayout,
    StudioSpacing,
    VectorGuide,
    layout_lyrics,
)
from .placement import (
    KaraokeRows,
    Layout,
    LayoutContext,
    LineLayoutRequest,
    Placement,
    _line_fields,
    _RowMetrics,
    validate_placements,
)


@dataclass(frozen=True)
class LyricSource:
    """An immutable source view used by Track predicates and metadata functions.

    id identifies source content independently of its track/view. Original
    timing intervals remain in lyrics; display is the original ASS visibility.
    An optional chapter groups consecutive sources. The first selected line of a
    chapter starts a fresh row rotation by default, even without a visible cue.
    """

    id: str
    record_index: int | None
    style: str
    actor: str
    effect: str
    display: Lifetime
    text_data: DocumentText
    projection: DocumentLyrics | None = None
    chapter: str | None = None
    _imported: bool = field(default=False, repr=False, compare=False)

    @classmethod
    def from_lyrics(
        cls,
        id: str,
        lyrics: DocumentLyrics,
        *,
        display: Lifetime,
        style: str = "Default",
        actor: str = "",
        effect: str = "",
        chapter: str | None = None,
    ) -> LyricSource:
        """Create a structured source without synthesizing or replacing ASS records.

        The projection retains full-precision timing, appearance runs, ruby and
        cues. Regeneration requires supplying this source again; ASS output does
        not embed Python data or private serialization.
        """
        if not id:
            raise ValueError("structured lyrics need a stable source id")
        return cls(id, None, style, actor, effect, display, lyrics.source, lyrics, chapter)

    @cached_property
    def lyrics(self) -> DocumentLyrics:
        """Project selected lyrics lazily; unselected raw events need no support."""
        return (
            self.projection
            if self.projection is not None
            else parse_document_lyrics(self.text_data, start=self.display.start, ruby_layout=not self._imported)
        )

    @property
    def text(self) -> str:
        """Decoded body text, excluding ruby and custom markup."""
        return self.lyrics.body.text


@dataclass(frozen=True, kw_only=True)
class SourceFilter:
    """Select lyric sources by exact identity or authored metadata before layout.

    A tuple matches any of its values. All supplied fields must match the same
    source. An empty tuple selects no sources. Matching is case-sensitive.
    Marked ASS lyrics use the restored source effect. Chapters belong to
    structured sources. Use to_portable() as the source track's select option.
    """

    id: str | tuple[str, ...] | None = None
    style: str | tuple[str, ...] | None = None
    actor: str | tuple[str, ...] | None = None
    effect: str | tuple[str, ...] | None = None
    chapter: str | tuple[str, ...] | None = None

    def to_portable(self) -> dict[str, object]:
        """Return the select fields consumed by the native and Wasm track compilers."""
        return {name: value for name, value in (
            ("id", self.id), ("style", self.style), ("actor", self.actor),
            ("effect", self.effect), ("chapter", self.chapter),
        ) if value is not None}

    def _indices(self, sources: Iterable[LyricSource]) -> list[int]:
        rows = [(s.id, s.style, s.actor, s.effect, s.chapter) for s in sources]
        return _core.select_sources(self.to_portable(), rows)

    def __call__(self, source: LyricSource) -> bool:
        """Return whether this source matches all selected fields."""
        return bool(self._indices((source,)))


def _all_sources(source: LyricSource) -> bool:
    return True


@dataclass(frozen=True)
class _SourceById:
    """An exact selection the preset can resolve by index."""

    id: str

    def __call__(self, source: LyricSource) -> bool:
        return source.id == self.id


type LyricEffect = LyricRule | Callable[[LyricLine], LyricLine]


@dataclass(frozen=True, kw_only=True)
class Track:
    """An independent lyric stream with selection, placement and composable effects.

    With layout omitted, two bottom rows alternate left and right in the region.
    All times use seconds. preview/tail are desired, reducible display padding;
    automatic tail (None) targets one second after timing, including the exit,
    and prefers at least 0.2 seconds of hold. On a shared row, trim excess preview,
    then hold, then scale display-anchored transitions to fit. An explicit tail
    retains rigid animation durations. Timing and authored cue times stay fixed. The visual
    effects receive the measured, unpositioned line once before allocation.
    extrusion gives body and ruby a common solid side in local script pixels.
    LyricRule entries declare timing; callable entries decorate the line in order.
    Rule factories resolve once before decoration and bind to final target aliases.
    Authored visual intervals join occupancy; rule binding follows allocation.
    min_outline_gap is the minimum script-pixel clearance between hard strokes;
    zero allows touching outlines (the default) and None disables clearance. studio_spacing selects Studio ink-based cells
    for both body and readings. By default KaraokeRows uses Studio cells and
    Layout uses native advances. Horizontal palt selects the font’s proportional
    alternate widths for body and ruby and uses native advances by default. reserved_border declares the outer hard radius
    of custom or shared visual layers. Glow and motion do not reserve space.
    ruby_alignment shares a horizontal baseline across the line by default.
    chapter_cue names a Track.cues preset to show before the first line of
    each chapter if that line has no authored cues. An unchaptered track
    gets one cue at its first line. chapter_cue_placement controls where
    this automatic cue appears.
    Use "group" to apply ruby_gap separately to each reading group. ruby_gap
    sets hard-outline clearance in script pixels. Negative values allow overlap.
    vertical stacks cells downward with right-side readings. With no layout override,
    two columns rotate from right to left. Explicit layout allocators place the prepared blocks.
    right_to_left places shaped lyric cells from right to left, including readings.
    reverse_timing assigns the first authored window to the last timed lyric unit
    and reverses the built-in wipe. A predicate selects individual source lines.
    All animation evaluation and output belong to Scene.
    """

    id: str
    source: Callable[[LyricSource], bool] = _all_sources
    layout: Layout | KaraokeRows | None = None
    region: Box | None = None
    preview: float = 5.0
    tail: float | None = None
    effects: tuple[LyricEffect, ...] = ()
    theme: KaraokeTheme = field(default_factory=KaraokeTheme)
    cues: Mapping[str, CuePreset] = field(default_factory=dict)
    guide_symbols: Mapping[str, VectorGuide] = field(default_factory=dict)
    tags: frozenset[str] | Callable[[LyricSource], frozenset[str]] = frozenset()
    styles: tuple[Style, ...] = ()
    references: tuple[LineLayoutRequest, ...] = ()
    min_outline_gap: float | None = 0
    reserved_border: float = 0
    ruby_gap: float = 6
    ruby_alignment: Literal["line", "group"] = "line"
    studio_spacing: bool | StudioSpacing | None = None
    vertical: bool = False
    right_to_left: bool = False
    reverse_timing: bool | Callable[[LyricSource], bool] = False
    palt: bool = False
    extrusion: Extrusion | None = None
    chapter_cue: str | None = None
    chapter_cue_placement: Literal["inline", "independent"] = "independent"

    def __post_init__(self) -> None:
        if self.ruby_alignment not in ("line", "group"):
            raise ValueError("ruby_alignment must be line or group")
        if self.chapter_cue is not None and self.chapter_cue not in self.cues:
            raise ValueError("chapter_cue must name a Track.cues preset")
        if self.chapter_cue_placement not in ("inline", "independent"):
            raise ValueError("chapter_cue_placement must be inline or independent")
        finite(self.preview, self.tail or 0, self.reserved_border, self.min_outline_gap or 0, self.ruby_gap)
        if self.reserved_border < 0 or (
            self.min_outline_gap is not None and self.min_outline_gap < 0
        ):
            raise ValueError("outline clearance must be nonnegative")
        if not self.id:
            raise ValueError("Track needs a stable id")
        if self.preview < 0 or (self.tail is not None and self.tail < 0):
            raise ValueError("preview/tail must be nonnegative seconds")


@dataclass(frozen=True)
class LyricLinePlan:
    """Inspectable source/view association and final layout/animation binding."""

    track_id: str
    source: LyricSource
    layout_request: LineLayoutRequest
    placement: Placement
    line: LyricLine


@dataclass
class LyricScene(Scene):
    """A Scene with lyric arrangement snapshots and resolved track settings.

    Track settings include the effective theme on built-in effects. Plans describe
    the visible source lines when the scene was built for an interval.
    """

    plans: tuple[LyricLinePlan, ...] = ()
    track_settings: tuple[Track, ...] = field(default=(), repr=False, compare=False)

    @property
    def lines(self) -> tuple[LyricLine, ...]:
        """The bound lyric lines in track/source order."""
        return tuple(plan.line for plan in self.plans)


def _sources(document: Document, owner: str) -> tuple[LyricSource, ...]:
    records = {i: r for i, r in enumerate(document.records) if isinstance(r, Line)}
    if not records:
        return ()
    styles = document._lyric_styles()
    imported = document._imported
    rows = _core.bind_sources([(i, r.comment, r.effect, r.style, r.text) for i, r in records.items()],
                              owner, styles, " " if imported else _soft_break(document), imported)
    ids = _core.source_ids([(i, marked, _wire_record(records[i]) if marked is None else None)
                            for i, marked, _, _ in rows])
    result = []
    baselines: dict[str, TextAppearance] = {}
    for identifier, (index, _, effect, event) in zip(ids, rows, strict=True):
        record = records[index]
        text = _bound_view(index, "Default" if imported else record.style, event, styles, baselines)
        result.append(LyricSource(identifier, index, record.style, record.actor, effect,
                                  Lifetime(record.start_time / 1000, record.end_time / 1000),
                                  text, _imported=imported))
    return tuple(result)


def _retime(layout: LyricLayout, display: Lifetime) -> LyricLayout:
    """Adjust undecorated measured nodes before any animation binding."""

    def text(value: TextLayout) -> TextLayout:
        return replace(
            value,
            lifetime=display,
            characters=tuple(
                replace(item, object=replace(item.object, lifetime=display))
                for item in value.characters
            ),
        )

    return replace(
        layout,
        body=text(layout.body),
        ruby=tuple(replace(ruby, layout=text(ruby.layout)) for ruby in layout.ruby),
    )


def _visual_clocks(line: LyricLine) -> list[dict[str, object]]:
    """Describe fixed child windows and local clips before native allocation."""
    clocks: list[dict[str, object]] = []

    pending: list[tuple[SceneObject, int | None]] = [(line, None)]
    while pending:
        node, parent = pending.pop()
        if node.id in line._optional_objects:
            continue
        group = isinstance(node, ObjectGroup)
        fixed = node.lifetime != line.lifetime
        # Shared groups impose no constraint of their own. A shared leaf
        # still occupies any fixed window inherited from an ancestor.
        if fixed or node.animations or (parent is not None and not group):
            record: dict[str, object] = {}
            if parent is not None:
                record["parent"] = parent
            if fixed:
                record["lifetime"] = (node.lifetime.start, node.lifetime.end)
            if node.animations:
                record["clockStart"] = node.time_origin
                record["animations"] = [(clip.start, clip.end) for clip in node.animations]
            if group:
                record["group"] = True
                # A shared group's clips reserve their own clocks. Only fixed
                # groups constrain the lifetimes of their descendants.
                if fixed:
                    parent = len(clocks)
            clocks.append(record)
        if isinstance(node, ObjectGroup):
            pending.extend((child, parent) for child in reversed(node.children))
    return clocks


def _line_origins(source: str, track: str) -> Callable[[EventOrigin | None], EventOrigin]:
    @cache
    def stamp(previous: EventOrigin | None) -> EventOrigin:
        return EventOrigin(
            (SourceRef(source),) if previous is None
            else tuple(replace(ref, source_id=source) for ref in previous.sources),
            "lyric orchestration" if previous is None else previous.effect,
            (track,),
        )

    return stamp


def _cue_presets(
    presets: Mapping[str, CuePreset], recipe: KaraokeEffects | None, role_style: str | None,
    theme: KaraokeTheme, bpm: float | None,
) -> dict[str, CuePreset]:
    """Measure and bind each cue from the same factory result within one line."""
    result: dict[str, CuePreset] = {}
    for name, preset in presets.items():
        @cache
        def factory(
            context: CueContext,
            *,
            original: CueFactory = preset.factory,
            inherit: bool = preset.colors is None,
        ) -> CueContent:
            if inherit and recipe is not None:
                assert recipe.after_fill is not None and recipe.before_fill is not None
                before, after = context.colors.before, context.colors.after
                colors = PaintPair(
                    replace(before, fill=recipe.before_fill, outline=recipe.before_outline or before.outline,
                                secondary_outline=recipe.secondary_outline,
                                glow=recipe.base_glow if isinstance(recipe.base_glow, Glow) else None),
                    replace(after, fill=recipe.after_fill, outline=recipe.after_outline or after.outline,
                                secondary_outline=recipe.after_secondary_outline or recipe.secondary_outline,
                                glow=recipe.glow if isinstance(recipe.glow, Glow) else None),
                )
                material = _style_material(recipe.material, role_style)
                gradient = material if isinstance(material, LyricGradient) else None
                base = _style_material(recipe.base_material, role_style)
                context = replace(context, colors=colors, gradient=gradient,
                                  base_gradient=base if isinstance(base, LyricGradient) else None)
            elif inherit:
                before, after = context.colors.before, context.colors.after
                context = replace(context, colors=PaintPair(
                    replace(before, fill=theme.before_fill or before.fill, outline=theme.before_outline or before.outline),
                    replace(after, fill=theme.after_fill or after.fill, outline=theme.after_outline or after.outline),
                ))
            if recipe is not None and recipe.highlight.startswith("zoom_pulse"):
                context = replace(context, zoom_pulse_curve_level=recipe.zoom_pulse_curve_level)
            return original(context)

        lead, duration = preset.resolve_timing(bpm=bpm)
        result[name] = replace(preset, factory=factory, lead=lead, duration=duration)
    return result


def _rule_clocks(bindings: tuple[_LyricBinding, ...]) -> tuple[_core.TrackRule, ...]:
    return tuple((b.at, b.duration, b.offset, b.target.role == "cue", b.flexible) for b in bindings)


def _row_metrics(layout: LyricLayout, bounds: Box, border: float, secondary_width: float) -> _RowMetrics | None:
    body = layout.body
    if not body.characters:
        return None
    glyph = body.characters[0]
    baseline = glyph.bounds.top + (glyph.baseline or 0) * glyph.object.state.scale.y
    return _RowMetrics(*_core.row_metrics(
        (body.bounds.top, body.bounds.height, bounds.top, bounds.height, baseline, border, secondary_width),
        (item.object.state.border for item in body.characters),
        ((item.bounds.top, item.object.state.border) for ruby in layout.ruby for item in ruby.layout.characters),
    ))


def _preview_slice(
    sources: list[LyricSource], track: Track, layout: Layout | KaraokeRows, window: Lifetime,
) -> slice:
    """Keep strict row rotation, co-visible row heights and adjacent handoffs."""
    if (type(layout) is not Layout or layout.policy != "strict" or layout.reset_after is not None
            or track.tail is not None or track.cues or track.guide_symbols or track.vertical
            or track.reverse_timing or not isinstance(track.tags, frozenset) or len(track.effects) > 1):
        return slice(0, None)
    entry = exit = release = 0.0
    for effect in track.effects:
        padding = effect._preview_padding() if type(effect) is KaraokeEffects else None
        if padding is None:
            return slice(0, None)
        entry, exit, release = padding
    rows = []
    styles: set[str] = set()
    for i, source in enumerate(sources):
        body = source.lyrics.body
        if source.record_index is not None or body.cues or not body.text.strip():
            return slice(0, None)
        styles.update(run.appearance.style for run in body.runs)
        # With automatic row gaps the global maximum body font size affects
        # even windows that contain just one line. Keep the full batch if it varies.
        if layout.gap is None and len(styles) > 1:
            return slice(0, None)
        spans = [seg.timing for unit in source.lyrics.units for seg in unit.segments]
        if not spans:
            return slice(0, None)
        lo, hi = min(s.start for s in spans), max(s.end for s in spans)
        reset = (layout.reset_on_lead and source.chapter is not None and
                 (i == 0 or source.chapter != sources[i - 1].chapter))
        rows.append(((source.display.start, source.display.end), (lo, hi), reset))
    return _core.preview_slice({"rows": min(layout.rows, len(rows) + 1), "window": [window.start, window.end],
                                "preview": track.preview, "padding": [entry, exit, release],
                                "measuredGaps": layout.gap is None, "lines": rows})


@dataclass
class _PreparedTrack:
    track: Track
    layout: Layout | KaraokeRows
    selected: list[LyricSource]
    batch: tuple[LineLayoutRequest, ...]
    placements: list[Placement]
    unplaced_lines: dict[str, LyricLine]
    row_cue_offsets: dict[str, Vec2]
    bindings_by_line: dict[str, tuple[_LyricBinding, ...]]


def _finish_line(
    track: Track, source: LyricSource, layout_request: LineLayoutRequest, placement: Placement,
    line: LyricLine, bindings: tuple[_LyricBinding, ...], row_cue_offsets: dict[str, Vec2],
    paint: Callable[[LyricLine], LyricLine] | None,
) -> LyricLine:
    if paint is not None:
        line = paint(line)
        if line.lifetime != layout_request.requested_display:
            line = line.with_display(layout_request.requested_display)
    if line.lifetime != placement.display:
        line = line.with_display(placement.display)
    entry_scale, exit_scale = _core.transition_fit(
        layout_request.timing.start, layout_request.timing.end, placement.display.start, placement.display.end,
        layout_request.entrance, layout_request.exit, layout_request._adaptive_handoff,
    )
    for decorate in line._at_placement or ():
        line = decorate(line, entry_scale, exit_scale)
    line = replace(
        line, _at_placement=None, _fit_display=False, _flexible_end=0,
        _optional_display=(), _optional_objects=frozenset(),
        state=replace(line.state, position=line.state.position + placement.position),
    )
    glyphs = (frozenset(t.node_id for t in line.query("character", "ruby"))
              if track.extrusion else frozenset())
    if row_cue_offsets:
        line = replace(line, independent=tuple(
            replace(cue, state=replace(cue.state, position=row_cue_offsets[cue.id] + line.state.position))
            if cue.id in row_cue_offsets else cue for cue in line.independent
        ))
    fit = _RuleFit(entry_scale, exit_scale, placement.display.end, placement.display.end - layout_request.exit * exit_scale,
                   layout_request.timing.end, layout_request._adaptive_handoff, placement.row)
    line = line._bind(bindings, stamp=_line_origins(source.id, track.id), fit=fit,
                      extrusion=track.extrusion, glyphs=glyphs)
    return line


def _boxes_overlap(a: Box, b: Box) -> bool:
    return (
        a.left < b.right
        and b.left < a.right
        and a.top < b.top + b.height
        and b.top < a.top + a.height
    )


def _placed_box(request: LineLayoutRequest, placement: Placement) -> Box:
    return Box(
        placement.position.x + request.bounds.left,
        placement.position.y + request.bounds.top,
        request.bounds.width,
        request.bounds.height,
    )


def _resolve_cross_track_overlaps(prepared: list[_PreparedTrack]) -> None:
    """Resolve temporal collisions between distinct tracks whose placed boxes intersect.

    Same-source layered views are left untouched. When optional preview or tail
    padding causes two tracks to occupy overlapping pixels at the same time,
    shorten optional padding (and scale adaptive transitions when allowed) using
    the same handoff rules as a shared row. Emit a UserWarning if required
    timing or animation windows still overlap.
    """
    if len(prepared) < 2:
        return

    entries: list[tuple[_PreparedTrack, int, LineLayoutRequest]] = []
    sources: dict[str, int] = {}
    batch = array("d")
    for track_idx, item in enumerate(prepared):
        gap = item.layout.lane_gap if isinstance(item.layout, KaraokeRows) else 0.
        for i, (source, req, placement) in enumerate(zip(item.selected, item.batch, item.placements, strict=True)):
            box = _placed_box(req, placement)
            batch.extend(_line_fields(req))
            batch.extend((track_idx, sources.setdefault(source.id, len(sources)), box.left, box.top,
                          box.right, box.top + box.height, gap, placement.display.start, placement.display.end))
            entries.append((item, i, req))

    warned: set[tuple[str, str]] = set()
    for kind, previous, following, lo, hi in _core.track_handoffs(batch):
        old_track, j, old = entries[int(previous)]
        new_track, i, new = entries[int(following)]
        if kind:
            pair = old.id, new.id
            if pair not in warned:
                warned.add(pair)
                warn(
                    f"Cross-track lyric overlap between {old.id} and {new.id} "
                    f"from {lo:.3f}s to {hi:.3f}s "
                    f"(required windows {old.required_display.end:.3f}s > {new.required_display.start:.3f}s); "
                    "separate track regions or anchors to avoid overlapping subtitles.",
                    UserWarning,
                    stacklevel=4,
                )
            continue
        prior = old_track.placements[j]
        if lo != prior.display.end:
            old_track.placements[j] = replace(
                prior, display=Lifetime(prior.display.start, lo),
                adjustments=(*prior.adjustments, f"tail shortened for {new.id}"),
            )
        later = new_track.placements[i]
        if hi != later.display.start:
            new_track.placements[i] = replace(
                later, display=Lifetime(hi, later.display.end),
                adjustments=(*later.adjustments, f"preview shortened after {old.id}"),
            )

    for item in prepared:
        validate_placements(item.batch, tuple(item.placements))


def build_lyric_scene(
    document: Document,
    *,
    tracks: tuple[Track, ...],
    owner: str = "karaoke",
    inputs: tuple[LyricSource, ...] = (),
    theme: KaraokeTheme = _EMPTY_THEME,
    bpm: float | None = None,
    preview_interval: tuple[float, float] | None = None,
) -> LyricScene:
    """Measure, allocate and bind independent tracks into one ordinary Scene.

    Same-source views are allowed and have distinct visual identities. Original
    records are retained once as owner-marked comments. Re-preparing owned output
    removes only that owner's generated events and regenerates from its sources.
    When distinct tracks place different sources into overlapping screen boxes at
    overlapping times, optional preview/tail padding is shortened across tracks
    (scaling adaptive transitions when allowed), and a UserWarning is emitted if
    required timing or animation windows still collide.
    theme supplies shared catalog and cue colors. Track roles override only their
    declared channels, and explicit effect colors take precedence.
    bpm overrides the document tempo for automatic cue timing.
    inputs adds structured LyricSource values alongside the document's lyrics.
    Structured sources have no ASS record ownership. The caller's Document and
    reusable declarations are not mutated.
    preview_interval limits the returned plans and objects to lines or independent
    cues visible in this half-open interval of absolute seconds. Strict rows with bounded catalog effects retain neighboring handoffs
    and overlapping rows. Other allocators use the full batch. Omit it when later template code needs off-window objects
    or references them from visible objects.
    """
    return _build_lyric_scene(
        document, build_tracks=lambda _document, _sources: tracks,
        owner=owner, inputs=inputs, theme=theme,
        bpm=bpm, preview_interval=preview_interval,
    )


def _build_lyric_scene(
    document: Document,
    *,
    build_tracks: Callable[[Document, tuple[LyricSource, ...]], tuple[Track, ...]],
    owner: str,
    inputs: tuple[LyricSource, ...] = (),
    theme: KaraokeTheme = _EMPTY_THEME,
    bpm: float | None = None,
    preview_interval: tuple[float, float] | None = None,
) -> LyricScene:
    window = Lifetime(*preview_interval) if preview_interval is not None else None
    bpm = document.bpm if bpm is None else bpm
    _validate_bpm(bpm)
    if not owner:
        raise ValueError("lyric scene owner cannot be empty")
    if type(document) is Document:
        source_document = Document(
            records=strip_generated_records(
                list(document.records), generated_prefix(owner), set(),
            ),
            meta=Record(document.meta),
            lyric_sources=tuple(
                copy(source) if type(source) is LyricSource else deepcopy(source)
                for source in document.lyric_sources
            ),
            bpm=document.bpm,
        )
        source_document._imported = document._imported
    else:
        source_document = deepcopy(document)
        source_document.records = strip_generated_records(
            source_document.records, generated_prefix(owner), set()
        )
    # A structured source owns an immutable projection. Keep the per-source
    # lazy property cache private without cloning every reading and note.
    structured = (*source_document.lyric_sources,
                  *(copy(source) if type(source) is LyricSource else deepcopy(source) for source in inputs))
    if any(source.record_index is not None for source in structured):
        raise ValueError(
            "structured inputs must be sources without ASS record ownership"
        )
    sources = (*_sources(source_document, owner), *structured)
    tracks = build_tracks(source_document, sources)
    if len({track.id for track in tracks}) != len(tracks):
        raise ValueError("duplicate Track ids")
    source_by_id = {source.id: source for source in sources}
    if len(source_by_id) != len(sources):
        raise ValueError("duplicate lyric source ids")
    scene = LyricScene(source_document, owner=owner)
    plans: list[LyricLinePlan] = []
    source_styles = tuple(source_document._lyric_styles().values())
    track_settings: list[Track] = []
    canvas_region = Box(0, 0, source_document.meta.res_x, source_document.meta.res_y)
    track_regions = [declaration.region or canvas_region for declaration in tracks]
    has_overlapping_regions = any(
        _boxes_overlap(track_regions[a], track_regions[b])
        for a in range(len(track_regions))
        for b in range(a + 1, len(track_regions))
    )
    prepared: list[_PreparedTrack] = []
    preview_paint: dict[str, Callable[[LyricLine], LyricLine]] = {}
    for declaration in tracks:
        if type(declaration) is Track:
            track = replace(
                declaration,
                layout=(
                    declaration.layout
                    if declaration.layout is None or type(declaration.layout) in (Layout, KaraokeRows)
                    else deepcopy(declaration.layout)
                ),
                effects=tuple(
                    effect
                    if type(effect) in (KaraokeEffects, LyricRule, LyricHighlights, LyricParticles)
                    else deepcopy(effect)
                    for effect in declaration.effects
                ),
                cues=dict(declaration.cues),
                guide_symbols=dict(declaration.guide_symbols),
            )
        else:
            track = deepcopy(declaration)
        palette = theme.overlay(track.theme)
        track = replace(track, effects=tuple(
            effect.with_theme(palette) if isinstance(effect, KaraokeEffects) else effect
            for effect in track.effects
        ))
        track_settings.append(track)
        layout = KaraokeRows() if track.layout is None else track.layout
        horizontal_rtl = track.right_to_left and not track.vertical
        studio_spacing = (isinstance(layout, KaraokeRows) and not track.palt if track.studio_spacing is None
                          else track.studio_spacing)
        candidates: Iterable[LyricSource]
        if isinstance(track.source, _SourceById):
            source = source_by_id.get(track.source.id)
            candidates = () if source is None else (source,)
        elif isinstance(track.source, SourceFilter):
            candidates = (sources[i] for i in track.source._indices(sources))
        else:
            candidates = (source for source in sources if track.source(source))
        selected = sorted(
            candidates,
            key=lambda source: min(
                (
                    segment.timing.start
                    for unit in source.lyrics.units
                    for segment in unit.segments
                ),
                default=source.display.start,
            ),
        )
        selection = (
            _preview_slice(selected, track, layout, window)
            if window and not has_overlapping_regions
            else slice(0, None)
        )
        original = selected
        selected = selected[selection]
        track_document = Document([*source_styles, *track.styles], source_document.meta)
        allocation_inputs: list[LineLayoutRequest] = []
        unplaced_lines: dict[str, LyricLine] = {}
        row_cue_offsets: dict[str, Vec2] = {}
        bindings_by_line: dict[str, tuple[_LyricBinding, ...]] = {}
        border = max(
            [track.reserved_border]
            + [
                effect._hard_border
                for effect in track.effects
                if isinstance(effect, (LyricHighlights, KaraokeEffects))
            ]
        )
        secondary_width = max((e._secondary_width for e in track.effects
                               if isinstance(e, (LyricHighlights, KaraokeEffects))), default=0)
        recipe = next((e for e in track.effects if isinstance(e, KaraokeEffects)), None)
        defer_eligible = (recipe is not None and len(track.effects) == 1)
        for track_index, source in enumerate(selected, start=selection.start):
            identity = f"track:{quote(track.id, safe='')}/{source.id}"
            reverse = track.reverse_timing(source) if callable(track.reverse_timing) else track.reverse_timing
            lyrics = source.lyrics._reverse_timing() if reverse else source.lyrics
            chapter_start = track_index == 0 or source.chapter != original[track_index - 1].chapter
            if track.chapter_cue and chapter_start and not lyrics.body.cues:
                preset = track.cues[track.chapter_cue]
                if source.display.start >= preset.resolve_timing(bpm=bpm)[0]:
                    marker = CueMarker("chapter", track.chapter_cue, placement=track.chapter_cue_placement)
                    lyrics = replace(lyrics, body=replace(lyrics.body, cues=(marker,)))
            spans = tuple(
                segment.timing
                for unit in lyrics.units
                for segment in unit.segments
            )
            if not spans:
                raise ValueError(f"{source.id}: lyric source has no timing intervals")
            start, end = (
                min(span.start for span in spans),
                max(span.end for span in spans),
            )
            timing = TimeSpan(start, end)
            tags = (
                track.tags if isinstance(track.tags, frozenset) else track.tags(source)
            )
            plan_window = partial(_core.track_window, (source.display.start, source.display.end),
                                  (start, end), track.preview, track.tail)
            initial_window = plan_window()
            display = Lifetime(*initial_window["base"])
            bare = layout_lyrics(
                track_document,
                lyrics,
                id=identity,
                display=display,
                min_outline_gap=track.min_outline_gap,
                reserved_border=border, secondary_width=secondary_width,
                ruby_gap=track.ruby_gap,
                ruby_alignment=track.ruby_alignment,
                studio_spacing=studio_spacing,
                palt=track.palt,
                guide_symbols=track.guide_symbols,
                right_to_left=horizontal_rtl, vertical=track.vertical,
            )
            role_style = next((g.source_style for g in bare.body.characters if g.object.text.strip()), None)
            local_presets = _cue_presets(track.cues, recipe, role_style, palette, bpm)
            cued = bind_lyric_cues(bare, local_presets, bpm=bpm)
            line = LyricLine.from_layout(
                cued.lyrics, tags=tags, inline=cued.inline, independent=cued.independent,
                track_index=track_index,
            )
            bindings = line._resolve(
                tuple(
                    effect for effect in track.effects if isinstance(effect, LyricRule)
                )
            )
            bindings_by_line[identity] = bindings
            rule_clocks = _rule_clocks(bindings)
            cue_clocks = tuple((cue.lifetime.start, cue.lifetime.end) for cue in cued.cues
                               if cue.marker.placement == "inline" or cue.preset.line_edge)
            if rule_clocks or cue_clocks:
                initial_window = plan_window(rules=rule_clocks, cues=cue_clocks)
            display = Lifetime(*initial_window["display"])
            if display != bare.body.lifetime:
                cued = bind_lyric_cues(_retime(bare, display), local_presets, bpm=bpm)
                line = LyricLine.from_layout(
                    cued.lyrics, tags=tags, inline=cued.inline, independent=cued.independent,
                    track_index=track_index,
                )
            line = line._keep_target_catalog(replace(line, _at_placement=(), _fit_display=track.tail is None))
            for effect in track.effects:
                if isinstance(effect, LyricRule):
                    continue
                if isinstance(effect, KaraokeEffects) and (reverse or horizontal_rtl):
                    effect = replace(effect, reverse_wipe=horizontal_rtl != (reverse or effect.reverse_wipe))
                if isinstance(effect, LyricParticles) and effect.color is None:
                    effect = replace(effect, color=recipe.after_fill if recipe else palette.after_fill)
                # Catalog colors were bound once for the Track and its cues.
                # Subclasses and custom callables keep their own entry point.
                if type(effect) is KaraokeEffects:
                    line = effect._decorate(
                        line, preview_paint=preview_paint if defer_eligible and (
                            window is not None or (not cued.cues and effect._independent_paint)
                        ) else None,
                    )
                else:
                    line = effect(line)
                if not isinstance(line, LyricLine) or line.id != identity:
                    raise ValueError(
                        f"{identity}: visual factory must preserve lyric identity"
                    )
            later = _rule_clocks(line._scheduled)
            if line._scheduled:
                bindings_by_line[identity] = (*bindings, *line._scheduled)
                line = line._keep_target_catalog(replace(line, _scheduled=()))
            window_plan = plan_window(
                rules=rule_clocks, scheduled=later, cues=cue_clocks,
                authored=(line.lifetime.start, line.lifetime.end), flexible_end=line._flexible_end,
                required=tuple((s.start, s.end) for s in line.required_display), visuals=_visual_clocks(line),
                optional=tuple((s.start, s.end) for s in line._optional_display),
            )
            display = Lifetime(*window_plan["display"])
            reserved = Lifetime(*span) if (span := window_plan["reserved"]) is not None else None
            if identity not in preview_paint and line.lifetime != display:
                line = line.with_display(display)
            unplaced_lines[identity] = line
            cue_bounds = tuple(
                Box(
                    cue.position.x,
                    cue.position.y,
                    cue.content.width,
                    cue.content.height,
                )
                for cue in cued.cues
                if cue.marker.placement == "inline"
            )
            bounds = line.layout.bounds
            edges = [(marker, group) for marker, group in zip(
                (cue for cue in cued.cues if cue.marker.placement == "independent"), cued.independent, strict=True
            ) if marker.preset.line_edge is not None]
            if cue_bounds or edges:
                box, positions = _core.cue_row({
                    "bounds": _rect(bounds), "inline": [_rect(b) for b in cue_bounds], "rightToLeft": horizontal_rtl,
                    "obstacles": [_rect(g.bounds) for g in line.layout.body.characters] + [
                        _rect(g.bounds) for r in line.layout.ruby for g in r.layout.characters],
                    "edges": [(cue.preset.line_edge, [cue.content.width, cue.content.height], cue.gap) for cue, _ in edges],
                })
                bounds = Box(*box)
                row_cue_offsets.update((group.id, Vec2(*position))
                                       for (_, group), position in zip(edges, positions, strict=True))
            allocation_inputs.append(
                LineLayoutRequest(
                    id=identity,
                    timing=timing,
                    requested_display=display,
                    bounds=bounds,
                    body_bounds=line.layout.body.bounds,
                    body_font_size=max((g.object.font_size for g in bare.body.characters), default=None),
                    em_size=line.query("line")[0].em_size,
                    _vertical=track.vertical,
                    _lyric_width=bare.bounds.width if cue_bounds else None,
                    _row_metrics=None if track.vertical else _row_metrics(line.layout, bounds, border, secondary_width),
                    _adaptive_handoff=track.tail is None,
                    entrance=window_plan["entrance"],
                    exit=window_plan["exit"],
                    sources=(SourceRef(source.id),),
                    tags=tags,
                    cues=lyrics.body.cues,
                    lead=bool(lyrics.body.cues) or (source.chapter is not None and chapter_start),
                    reserved=reserved,
                )
            )
        batch = tuple(allocation_inputs)
        region = track.region or Box(
            0, 0, source_document.meta.res_x, source_document.meta.res_y
        )
        placements = layout.allocate(
            batch, LayoutContext(region, track.references, source_document.meta.res_y)
        )
        validate_placements(batch, placements)
        prepared.append(
            _PreparedTrack(
                track=track,
                layout=layout,
                selected=selected,
                batch=batch,
                placements=list(placements),
                unplaced_lines=unplaced_lines,
                row_cue_offsets=row_cue_offsets,
                bindings_by_line=bindings_by_line,
            )
        )

    _resolve_cross_track_overlaps(prepared)

    for item in prepared:
        track = item.track
        by_id = {placement.id: placement for placement in item.placements}
        rows: list[tuple[LyricSource, LineLayoutRequest, Placement]] = []
        for source, layout_request in zip(item.selected, item.batch, strict=True):
            placement = by_id[layout_request.id]
            line = item.unplaced_lines[layout_request.id]
            if source.record_index is not None:
                scene.replace_source(source.record_index)
                record = source_document.records[source.record_index]
                assert isinstance(record, Line)
                source_document.records[source.record_index] = replace(
                    record,
                    effect=write_source_marker(owner, source.id, source.effect),
                )
            if window is not None and not any(
                lifetime.start < window.end and window.start < lifetime.end
                for lifetime in (placement.display, *(cue.lifetime for cue in line.independent))
            ):
                continue
            rows.append((source, layout_request, placement))

        from ..karaoke_effects import _PlannedPaint
        from ._planned_rows import plan_row

        for source, layout_request, placement in rows:
            unplaced = item.unplaced_lines[layout_request.id]
            bindings = item.bindings_by_line[layout_request.id]
            paint = preview_paint.pop(layout_request.id, None)
            finish = partial(
                _finish_line, item.track, source, layout_request, placement, unplaced,
                bindings, item.row_cue_offsets, paint,
            )
            if (
                isinstance(paint, _PlannedPaint)
                and not item.row_cue_offsets
                and type(unplaced) is LyricLine
                and unplaced.clip is None
                and unplaced.reference is None
                and not unplaced.independent
            ):
                line = plan_row(
                    item.track, source, layout_request, placement, unplaced, bindings,
                    paint, finish, _line_origins(source.id, track.id),
                )
            else:
                line = finish()
            scene.add(*line.objects)
            plans.append(LyricLinePlan(track.id, source, layout_request, placement, line))
    for source in sources:
        index = source.record_index
        if index is not None and index not in scene.replace_records:
            record = source_document.records[index]
            assert isinstance(record, Line)
            source_document.records[index] = replace(
                record, comment=False, effect=source.effect
            )
    scene.plans = tuple(plans)
    scene.track_settings = tuple(track_settings)
    return scene
