//! Project a shaped glyph's traversal onto its timed body's highlight axis.
use super::{measure, Cell};
use std::slice;

pub(crate) struct Arrival<'a> {
    pub cells: &'a [Cell],
    pub ordered: bool,
    pub length: usize,
    pub siblings: std::ops::Range<usize>,
    pub host: [f64; 2],
    pub drawing: [f64; 2],
    pub automatic: bool,
    pub rtl: bool,
    pub studio: bool,
}
impl Arrival<'_> {
    /// Return no crossing for a zero-width host or an empty swept silhouette.
    pub fn region(&self, index: usize) -> Result<Option<[f64; 2]>, &'static str> {
        let group = self
            .cells
            .get(self.siblings.clone())
            .ok_or("invalid arrival group")?;
        let glyph = self
            .cells
            .get(index)
            .filter(|_| self.siblings.contains(&index))
            .ok_or("invalid arrival glyph")?;
        let [anchor, width] = self.host;
        let [mut origin, mut span] = self.drawing;
        if width == 0. || span == 0. {
            return Ok(None);
        }
        let first = if self.rtl {
            self.siblings.end - 1
        } else {
            self.siblings.start
        };
        let next = if self.rtl {
            index.checked_sub(1)
        } else {
            Some(index + 1)
        }
        .filter(|i| self.siblings.contains(i))
        .map(|i| &self.cells[i]);
        let mut left = if index == first {
            origin
        } else {
            glyph.bounds[0]
        };
        let mut right = next.map_or(origin + span, |c| c.bounds[0]);
        if self.automatic {
            let [x, y, w, h] = glyph.bounds;
            let query = [
                group[0].first,
                group[group.len() - 1].stop,
                1.,
                glyph.clearance,
                x,
                y,
                w,
                h,
            ];
            let [_, x, _, w, _] = measure(
                Cell::measurement_slice(self.cells, [query[0], query[1]], self.ordered),
                query,
                self.length,
                self.studio,
                self.rtl,
            );
            if w == 0. {
                return Ok(None);
            }
            origin = x;
            span = w;
            let stop = origin + span;
            left = left.clamp(origin, stop);
            right = next
                .map_or(stop, |n| n.bounds[0] - n.clearance + glyph.clearance)
                .clamp(origin, stop);
        }
        if right < left {
            return Err("non-monotone character positions cannot define arrival");
        }
        let project = |x: f64| anchor + (x - origin) * width / span;
        Ok(Some([
            if left == origin {
                anchor
            } else {
                project(left)
            },
            if right == origin + span {
                anchor + width
            } else {
                project(right)
            },
        ]))
    }
}

/// # Safety
/// cells spans n measured glyphs, axes spans (host x,width,drawing x,width),
/// and out receives two coordinates when this function returns 1.
#[unsafe(no_mangle)]
unsafe extern "C" fn kara_arrival_region(
    cells: *const Cell,
    n: usize,
    length: usize,
    first: usize,
    stop: usize,
    index: usize,
    axes: *const [f64; 4],
    flags: u32,
    out: *mut [f64; 2],
) -> i32 {
    let [x, w, u, v] = unsafe { *axes };
    let arrival = Arrival {
        ordered: false,
        cells: if n == 0 {
            &[]
        } else {
            unsafe { slice::from_raw_parts(cells, n) }
        },
        length,
        siblings: first..stop,
        host: [x, w],
        drawing: [u, v],
        automatic: flags & 4 != 0,
        rtl: flags & 2 != 0,
        studio: flags & 1 != 0,
    };
    match arrival.region(index) {
        Ok(Some(region)) => {
            unsafe { *out = region };
            1
        }
        Ok(None) => 0,
        Err(_) => -1,
    }
}

/// Earliest entrance, center and completion in a round of linear passes.
/// A shared boundary belongs to the following pass for an entrance and to
/// the preceding pass for a completion, even when a rest separates them.
pub(crate) fn crossings(
    region: [f64; 2],
    passes: impl IntoIterator<Item = [f64; 4]>,
) -> [Option<f64>; 3] {
    let [left, right] = region;
    let mut times: [Option<f64>; 3] = [None; 3];
    for [start, stop, from, to] in passes {
        if from == to {
            continue;
        }
        let center = (left + right) / 2.;
        let points = if from < to {
            [left, center, right]
        } else {
            [right, center, left]
        };
        for (i, point) in points.into_iter().enumerate() {
            if point < from.min(to)
                || point > from.max(to)
                || (i == 0 && point == to)
                || (i == 2 && point == from)
            {
                continue;
            }
            let time = start + (point - from) / (to - from) * (stop - start);
            times[i] = Some(times[i].map_or(time, |v| v.min(time)));
        }
    }
    times
}

/// # Safety
/// passes spans n linear passes with absolute endpoints and oriented axis.
/// out receives three clocks. Missing crossings are encoded as negative values.
#[unsafe(no_mangle)]
unsafe extern "C" fn kara_arrival_clocks(
    left: f64,
    right: f64,
    passes: *const [f64; 4],
    n: usize,
    out: *mut [f64; 3],
) {
    let passes = if n == 0 {
        &[]
    } else {
        unsafe { slice::from_raw_parts(passes, n) }
    };
    unsafe { *out = crossings([left, right], passes.iter().copied()).map(|t| t.unwrap_or(-1.)) };
}
