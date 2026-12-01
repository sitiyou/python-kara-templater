//! Find the source intervals that can overlap a shaped cluster. Visual rows may
//! arrive in painter order; keep a linear fallback for those callers.
use std::ops::Range;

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

