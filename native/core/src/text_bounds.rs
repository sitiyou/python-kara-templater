//! Measure shaped source ranges and primary-ink sweep bounds in a shared batch.
mod animated;
pub(crate) mod arrival;
pub(crate) mod ranges;
pub(crate) mod wipe;
use std::slice;

#[derive(Default)]
struct Bounds(Option<[f64; 4]>);

impl Bounds {
    fn include(&mut self, [l, t, w, h]: [f64; 4]) {
        self.0 = Some(self.0.map_or([l, t, l + w, t + h], |[a, b, c, d]| {
            [a.min(l), b.min(t), c.max(l + w), d.max(t + h)]
        }));
    }

    fn rect(self) -> Option<[f64; 4]> {
        self.0.map(|[l, t, r, b]| [l, t, r - l, b - t])
    }
}

pub(crate) fn union(boxes: impl Iterator<Item = [f64; 4]>) -> Option<[f64; 4]> {
    let mut bounds = Bounds::default();
    boxes.for_each(|r| bounds.include(r));
    bounds.rect()
}

#[repr(C)]
pub(crate) struct Cell {
    pub(crate) first: f64,
    pub(crate) stop: f64,
    pub(crate) bounds: [f64; 4],
    pub(crate) ink: [f64; 4],
    pub(crate) has_ink: f64,
    pub(crate) clearance: f64,
    pub(crate) border: f64,
}

impl Cell {
    fn range(&self) -> [f64; 2] {
        [self.first, self.stop]
    }

    pub(crate) fn ordered(cells: &[Self]) -> bool {
        ranges::ordered(cells, Self::range)
    }

    // Studio sweep correction also needs the first cell starting at the stop.
    pub(crate) fn measurement_slice(cells: &[Self], interval: [f64; 2], ordered: bool) -> &[Self] {
        let hits = ranges::candidates(cells, interval, Self::range, ordered);
        &cells[hits.start..(hits.end + 1).min(cells.len())]
    }

    fn sweep(&self, studio: bool, gap: f64) -> Option<[f64; 4]> {
        let mut box_ = self.bounds;
        if studio {
            if self.has_ink == 0. {
                return None;
            }
            let [x, y, w, h] = self.ink;
            let start = box_[0];
            let edge = ((2. * self.border).round_ties_even() / 2.).floor();
            let left = start + (x - start).floor() - edge;
            let right = start + (x + w - start).ceil() + edge;
            box_ = [left, y, right - left, h];
        }
        box_[0] = box_[0] - self.clearance + gap;
        Some(box_)
    }
    fn edge(&self, right: bool) -> f64 {
        (if right {
            self.bounds[0] + self.bounds[2]
        } else {
            self.bounds[0]
        }) - self.clearance
    }
}

pub(crate) fn measure(
    cells: &[Cell],
    [start, stop, sweep, gap, x, y, _, height]: [f64; 8],
    length: usize,
    studio: bool,
    rtl: bool,
) -> [f64; 5] {
    if sweep == 0. && (start < 0. || stop <= start || stop > length as f64) {
        return [-1., 0., 0., 0., 0.];
    }
    let mut first = None;
    let mut last = None;
    let mut following = None;
    let mut bounds = Bounds::default();
    for cell in cells {
        if cell.first == stop && following.is_none() {
            following = Some(cell);
        }
        let hit = if sweep == 0. {
            cell.first < stop && cell.stop > start
        } else {
            cell.first >= start && cell.stop <= stop
        };
        if !hit {
            continue;
        }
        first.get_or_insert(cell);
        last = Some(cell);
        let rect = if sweep != 0. {
            cell.sweep(studio, gap)
        } else {
            Some(cell.bounds)
        };
        if let Some(rect) = rect {
            bounds.include(rect);
        }
    }
    if sweep == 0.
        && (first.is_none_or(|c| c.first != start) || last.is_none_or(|c| c.stop != stop))
    {
        return [0.; 5];
    }
    let Some(mut result) = bounds.rect().map(|[l, t, w, h]| [1., l, t, w, h]) else {
        return [1., x, y, 0., height];
    };
    if sweep != 0. && studio && stop < length as f64 {
        if let (Some(first), Some(last), Some(following)) = (first, last, following) {
            let (a, b, c) = (first.edge(rtl), last.edge(!rtl), following.edge(rtl));
            if a.min(b) <= c && c <= a.max(b) {
                let fraction = (c - a).abs() / ((b - a).abs() + 1.);
                let width = result[3] * fraction;
                if rtl {
                    result[1] = (result[1] + result[3]) - width;
                }
                result[3] = width;
            }
        }
    }
    result
}

/// # Safety
/// cells and requests span n and m aligned records respectively, and out
/// receives m disjoint records of (status,left,top,width,height).
#[unsafe(no_mangle)]
unsafe extern "C" fn kara_text_bounds(
    cells: *const Cell,
    n: usize,
    requests: *const [f64; 8],
    m: usize,
    length: usize,
    flags: u32,
    out: *mut [f64; 5],
) {
    let cells = if n == 0 {
        &[]
    } else {
        unsafe { slice::from_raw_parts(cells, n) }
    };
    let ordered = m > 1 && Cell::ordered(cells);
    for i in 0..m {
        let query = unsafe { *requests.add(i) };
        let measured = measure(
            Cell::measurement_slice(cells, [query[0], query[1]], ordered),
            query,
            length,
            flags & 1 != 0,
            flags & 2 != 0,
        );
        unsafe { *out.add(i) = measured };
    }
}

/// # Safety
/// cells and units span n and m records. The output starts with one u32 owner
/// per glyph (u32::MAX for unassigned), then (split,count,indices...) per unit.
/// Free the output using kara_free_bytes and the returned byte size.
#[unsafe(no_mangle)]
unsafe extern "C" fn kara_text_units(
    cells: *const Cell,
    n: usize,
    units: *const [f64; 2],
    m: usize,
    size: *mut usize,
) -> *mut u8 {
    let cells = if n == 0 {
        &[]
    } else {
        unsafe { slice::from_raw_parts(cells, n) }
    };
    let mut owners = vec![u32::MAX; n];
    let sorted = Cell::ordered(cells);
    let mut memberships = Vec::new();
    for i in 0..m {
        let [start, end] = unsafe { *units.add(i) };
        let header = memberships.len();
        memberships.extend([0u32, 0]);
        if start == end {
            continue;
        }
        for j in ranges::candidates(cells, [start, end], Cell::range, sorted) {
            let c = &cells[j];
            if start <= c.first && c.stop <= end {
                memberships.push(j as u32);
                memberships[header + 1] += 1;
                if owners[j] == u32::MAX {
                    owners[j] = i as u32;
                }
            } else if c.first < end && c.stop > start {
                memberships[header] = 1;
            }
        }
    }
    let bytes: Vec<_> = owners
        .into_iter()
        .chain(memberships)
        .flat_map(u32::to_le_bytes)
        .collect();
    unsafe { *size = bytes.len() };
    Box::into_raw(bytes.into_boxed_slice()) as *mut u8
}
