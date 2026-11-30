"""Lower independent catalog rows in their current context, then link in painter order."""

import gc
import multiprocessing
from array import array
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool

from ..._core import fragment_positions, fragment_schedule
from ..._workers import compiler_workers
from ...portable import _fragment_payload, _scene_payload
from .draws import HookDrawResolver
from .leaf_table import RowPasses, band_key
from .portable import Entry, _describe_orders, _SceneDescription

type _Context = tuple[HookDrawResolver, float, float, float | None, array[int]]
type _Part = tuple[bytes, array[int]]
_worker: _Context | None = None


def _initialize(context: _Context) -> None:
    global _worker
    _worker = context
    gc.freeze()


def _part(context: _Context, orders: array[int], settings: Entry) -> _Part:
    frames, first, stop, fps, band_ends = context
    emitted = array("I")
    scene = _describe_orders(_SceneDescription(frames, first, stop, fps, packed=True), orders, emitted, band_ends)
    scene.update(settings)
    return _scene_payload(scene), emitted


def _in_worker(orders: array[int]) -> _Part | None:
    assert _worker is not None
    try:
        return _part(_worker, orders, {})
    except Exception:
        # Reproduce failures in the caller with the original template exception.
        return None


def lower_rows(frames: HookDrawResolver, start: float, end: float, fps: float | None, settings: Entry) -> bytes | None:
    # Short windows already visit only intersecting draws. Starting a fork pool
    # pays off on full-size lyric compilations with multiple independent rows.
    if len(frames.leaves) < 2000 or start != 0 or end < frames.end:
        return None
    from ...lyrics._line_workers import independent_rows

    if not independent_rows:
        return None
    limit = compiler_workers(len(frames.leaves) // 700)
    if limit < 2:
        return None
    owners = {root: i for i, root in enumerate(independent_rows, start=1)}
    leaves = frames.leaves
    if isinstance(leaves, RowPasses):
        groups, band_ends = leaves.fragment_schedule(owners, limit, 700)
    else:
        passes = array("I")
        bands = {"": 0}
        for leaf in leaves:
            owner = owners.get(id(leaf.parents[0]), 0) if leaf.parents else 0
            passes.extend((owner, bands.setdefault(band_key(leaf), len(bands))))
        groups, band_ends = fragment_schedule(passes, limit, 700)
    if len(groups) == 1:
        return None
    remaining, *jobs = groups
    context: _Context = frames, start, end, fps, band_ends
    try:
        pool = ProcessPoolExecutor(len(jobs), mp_context=multiprocessing.get_context("fork"),
                                   initializer=_initialize, initargs=(context,))
    except OSError:
        return None
    with pool:
        try:
            futures = [pool.submit(_in_worker, orders) for orders in jobs]
        except (OSError, BrokenProcessPool):
            return None
        parts = [_part(context, remaining, settings)]
        for orders, future in zip(jobs, futures, strict=True):
            try:
                part = future.result()
            except (OSError, BrokenProcessPool):
                part = None
            parts.append(_part(context, orders, {}) if part is None else part)
    # Fused bands, wipes and empty outlines can eliminate source leaves. Only
    # draws actually emitted by a fragment enter the merged order.
    positions = []
    for orders, (_, emitted) in zip(groups, parts, strict=True):
        placement = fragment_positions(orders, emitted, band_ends=band_ends)
        assert placement is not None  # One worker owns every connected band.
        positions.append(placement)
    return _fragment_payload([data for data, _ in parts], positions=positions)
