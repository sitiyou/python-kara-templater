//! Find the source intervals that can overlap a shaped cluster. Visual rows may
//! arrive in painter order; keep a linear fallback for those callers.
use std::{ops::Range, slice};

pub(crate) fn ordered<T, I: PartialOrd>(items: &[T], bounds: fn(&T) -> [I; 2]) -> bool {
    items.iter().all(|v| {
        let [a, b] = bounds(v);
        a < b
    }) && items
        .windows(2)
        .all(|w| bounds(&w[0])[1] <= bounds(&w[1])[0])
}

pub(crate) fn candidates<T, I: PartialOrd>(
    items: &[T],
    [lo, hi]: [I; 2],
    bounds: fn(&T) -> [I; 2],
    ordered: bool,
) -> Range<usize> {
    if !ordered {
        return 0..items.len();
    }
    let first = items.partition_point(|v| bounds(v)[1] <= lo);
    let stop = items.partition_point(|v| bounds(v)[0] < hi);
    first..stop.max(first)
}

/// # Safety
/// Units are contiguous, possibly empty, logical source ranges. Glyphs and
/// output each contain n pairs. Output preserves the original glyph order.
#[no_mangle]
pub unsafe extern "C" fn kara_glyph_unit_ranges(
    units: *const [u64; 2],
    m: usize,
    glyphs: *const [u64; 2],
    n: usize,
    out: *mut [u64; 2],
) {
    if n == 0 {
        return;
    }
    let units = if m == 0 {
        &[]
    } else {
        slice::from_raw_parts(units, m)
    };
    for (&g, r) in slice::from_raw_parts(glyphs, n)
        .iter()
        .zip(slice::from_raw_parts_mut(out, n))
    {
        let hit = candidates(units, g, |u| *u, true);
        *r = [hit.start as u64, hit.end as u64];
    }
}
