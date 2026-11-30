"""Lower independent draw groups, then link their records into one ordinary shader.

Only the compiler is partitioned. The emitted scene has a single draw order,
clock, atlas, instruction table and GPU pass on every platform.
"""

from __future__ import annotations

from array import array
from collections import Counter, defaultdict
from dataclasses import dataclass
from enum import IntEnum
from itertools import islice
from math import ceil

from ..._core import MaskAtlas, relocate
from ..._workers import compiler_workers
from ...scene import TextObject
from .bands import band_key
from .clock import HookClock
from .draws import HookDrawResolver, _text_key
from .export import (
    _TILE,
    _HookRecordTable,
    _lower_draws,
    _SpanGroups,
)
from .materials import MaterialPrograms
from .wipes import match_wipe


class _Relocation(IntEnum):
    ADDRESS = 1
    NEGATIVE_ADDRESS = 2
    MASK = 3
    PAINT_CASE = 4
    MOTION_CASE = 5


class _LocalAtlas:
    def __init__(self) -> None:
        self.locations: dict[tuple[int, int, bytes], tuple[int, int]] = {}

    def add(self, width: int, height: int, pixels: bytes) -> tuple[int, int]:
        # Workers emit symbolic mask coordinates. Only the linker packs pixels.
        key = width, height, pixels
        point = self.locations.get(key)
        if point is None:
            point = self.locations[key] = len(self.locations), 0
        return point


_FLAGS = ("has_feather", "has_gradient", "has_fixed_stroke", "has_group_clip", "animated_colors",
          "has_motion", "has_composed", "has_bands", "has_batches")


@dataclass
class _Group:
    values: array[float]
    sites: dict[_Relocation, array[int]]
    masks: dict[tuple[int, int, bytes], tuple[int, int]]
    paints: tuple[str, ...]
    motions: tuple[str, ...]
    functions: tuple[str, ...]
    materials: MaterialPrograms
    material_sites: array[int]
    flags: tuple[str, ...]
    spans: bytes


_worker: tuple[HookDrawResolver, HookClock, float | None] | None = None


def _initialize(frames: HookDrawResolver, clock: HookClock, callback_fps: float | None) -> None:
    import gc

    # These immutable scene objects live for the duration of the forked job.
    # Scanning them in each worker dirties otherwise shared memory pages.
    gc.freeze()
    global _worker
    _worker = frames, clock, callback_fps


def _lower(intervals: list[tuple[int, int]]) -> _Group:
    assert _worker is not None
    frames, clock, callback_fps = _worker
    atlas, table = _LocalAtlas(), _HookRecordTable(clock, relocatable=True)
    table.has_materials = frames.has_materials
    width, height = frames.resolution
    spans = _lower_draws(frames, atlas, table, ceil(width / _TILE), ceil(height / _TILE),
                         None, callback_fps, intervals)
    table.materials.discard_draw_cache()
    table.values.frombytes(table.pool.records())
    sites = {kind: table.pool.sites(kind) for kind in _Relocation}
    return _Group(table.values, sites, atlas.locations, tuple(table.paints), tuple(table.programs),
                  tuple(table.functions), table.materials, table.pool.sites(6),
                  tuple(flag for flag in _FLAGS if getattr(table, flag)), spans)


def _try_lower(intervals: list[tuple[int, int]]) -> _Group | None:
    try:
        return _lower(intervals)
    except Exception:
        # Template exceptions may contain unpicklable callbacks. The normal
        # in-process lowering path reproduces the original diagnostic.
        return None


def _ranges(frames: HookDrawResolver, partitions: int) -> list[list[tuple[int, int]]]:
    # Keep masks of a glyph in one job so its outline and coverage caches
    # serve every occurrence. Absolute draw orders survive the global link.
    shapes: dict[object, list[tuple[int, int]]] = defaultdict(list)
    leaves = frames.leaves
    # Hot shapes still need several workers. Keep recurring placements in one
    # shard so the worker can reuse transforms and complete draw records.
    limit = max(1, 2 * ceil(len(leaves) / partitions))
    shape_keys = [_text_key(leaf.node) if isinstance(leaf.node, TextObject) else id(leaf.node.path)
                  for leaf in leaves]
    counts = Counter(shape_keys)
    bucket_sizes: dict[tuple[object, int], int] = defaultdict(int)
    first = 0
    previous_shape = group_shape = None
    for index, leaf in enumerate(leaves):
        node = leaf.node
        shape = shape_keys[index]
        shards = ceil(counts[shape] / limit)
        group: object = shape
        if shards > 1:
            bucket = shape, hash(node.state.position) % shards
            # Even one placement can have thousands of independent animations.
            group = bucket, bucket_sizes[bucket] // (2 * limit)
            bucket_sizes[bucket] += 1
        if index and group != previous_shape:
            previous = leaves[index - 1]
            band = band_key(previous)
            if (not band or band != band_key(leaf)) and match_wipe(previous, leaf) is None:
                shapes[group_shape].append((first, index))
                first = index
        if first == index:
            group_shape = group
        previous_shape = group
    if first < len(leaves):
        shapes[group_shape].append((first, len(leaves)))

    jobs: list[list[tuple[int, int]]] = [[] for _ in range(partitions)]
    costs = [0] * partitions
    groups = [(sum(b - a for a, b in runs), runs) for runs in shapes.values()]
    for cost, runs in sorted(groups, key=lambda group: -group[0]):
        worker = costs.index(min(costs))
        jobs[worker].extend(runs)
        costs[worker] += cost
    return [sorted(job) for job in jobs if job]


def lower_song(
    frames: HookDrawResolver, clock: HookClock, sample: float | None, callback_fps: float | None,
) -> tuple[MaskAtlas, _HookRecordTable, _SpanGroups, list[int]] | None:
    if sample is not None or len(frames.leaves) < 1000:
        return None
    active = sum(leaf.start < clock.end and leaf.end > clock.start for leaf in frames.leaves)
    workers = compiler_workers(active // 300) if active >= 1000 else 1
    if workers < 2:
        return None
    if workers <= 3 and active < 2400:
        # Cheap repeated masks rarely amortize a small process pool. Several
        # new glyphs or animated poses change that balance.
        shapes: set[object] = set()
        visible = (leaf for leaf in frames.leaves if leaf.start < clock.end and leaf.end > clock.start)
        for leaf in islice(visible, 0, None, max(1, active // 32)):
            node = leaf.node
            if workers > 2 and (node.animations or any(p.animations for p in leaf.parents)):
                break
            shapes.add(_text_key(node) if isinstance(node, TextObject) else id(node.path))
            if len(shapes) >= 4:
                break
        else:
            return None
    return _lower_partitioned(frames, clock, callback_fps, workers)


def _lower_partitioned(
    frames: HookDrawResolver, clock: HookClock, callback_fps: float | None, workers: int,
) -> tuple[MaskAtlas, _HookRecordTable, _SpanGroups, list[int]] | None:
    import multiprocessing as mp

    atlas, table = MaskAtlas(), _HookRecordTable(clock)
    table.has_materials = frames.has_materials
    width, height = frames.resolution
    table.values.extend((1, clock.start, clock.end, width, height, ceil(width / _TILE), 0))
    groups: _SpanGroups = []
    invocations: list[int] = []
    # Complex layers cluster by draw order. Several jobs per CPU balance the
    # work, while keeping recurring masks together can leave some jobs empty.
    partitions = min(workers * 3, max(workers, len(frames.leaves) // 150))
    jobs = _ranges(frames, partitions)
    workers = min(workers, len(jobs))
    if workers < 2:
        return None
    try:
        pool = mp.get_context("fork").Pool(workers, initializer=_initialize, initargs=(frames, clock, callback_fps))
    except OSError:
        return None
    with pool:
        for group in pool.imap(_try_lower, jobs):
            if group is None:
                return None
            data, sites = group.values, group.sites
            base = len(table.values)
            if base + len(data) >= 2**24 - 16:
                return None  # Use the compact serial table and its large-address alignment.
            relocate(data, sites[_Relocation.ADDRESS], 0, base=base)
            relocate(data, sites[_Relocation.NEGATIVE_ADDRESS], 1, base=base)
            try:
                # Local mask IDs follow insertion order in the worker's atlas.
                masks = [component for image in group.masks for component in atlas.add(*image)]
            except ValueError:
                return None  # Retry in the original atlas packing order.
            relocate(data, sites[_Relocation.MASK], 2, mapping=masks)
            for registry, names, kind in ((table.programs, group.motions, _Relocation.MOTION_CASE),
                                          (table.paints, group.paints, _Relocation.PAINT_CASE)):
                mapping = [registry.setdefault(name, len(registry)) for name in names]
                relocate(data, sites[kind], 3, mapping=mapping)
            material_ids = table.materials.merge(group.materials)
            relocate(data, group.material_sites, 3, mapping=material_ids)
            invocations.extend(base + idx for idx in group.material_sites)
            table.functions.update(dict.fromkeys(group.functions))
            for flag in group.flags:
                setattr(table, flag, True)
            table.values.extend(data)
            groups.append((base, group.spans))
    return atlas, table, groups, invocations
