//! Map kana-weighted progress to the primary ink of successive body glyphs.
use super::{measure, Cell};

pub(crate) type Pass = (usize, f64, f64, f64, f64);

pub(crate) fn plan(
    cells: &[Cell],
    length: usize,
    range: [f64; 2],
    flags: u32,
    parts: &[[f64; 4]],
) -> Result<Vec<Pass>, &'static str> {
    if parts.iter().any(|&[start, end, a, b]| {
        start > end
            || !(0. ..=1.).contains(&a)
            || !(a..=1.).contains(&b)
            || !start.is_finite()
            || !end.is_finite()
    }) {
        return Err("invalid body wipe interval or progress");
    }
    let unchanged = || {
        parts
            .iter()
            .enumerate()
            .map(|(i, &[a, b, c, d])| (i, a, b, c, d))
            .collect()
    };
    let [start, end] = range;
    let mut glyphs: Vec<_> = cells
        .iter()
        .filter(|c| c.first >= start && c.stop <= end)
        .collect();
    if glyphs.len() < 2 {
        return Ok(unchanged());
    }
    let reverse = flags & 4 != 0;
    let center = |c: &Cell| c.bounds[0] + c.bounds[2] / 2.;
    glyphs.sort_by(|a, b| {
        let order = center(a).total_cmp(&center(b));
        if reverse {
            order.reverse()
        } else {
            order
        }
    });
    let sorted = Cell::ordered(cells);
    let bounds = |lo, hi, c: &Cell| {
        let [x, y, w, h] = c.bounds;
        let [_, left, _, width, _] = measure(
            Cell::measurement_slice(cells, [lo, hi], sorted),
            [lo, hi, 1., c.clearance, x, y, w, h],
            length,
            flags & 1 != 0,
            flags & 2 != 0,
        );
        (left, width)
    };
    let first = glyphs[0];
    let (origin, width) = bounds(start, end, first);
    if width == 0. {
        return Ok(unchanged());
    }
    let mut slots = Vec::with_capacity(glyphs.len());
    let mut previous: f64 = 0.;
    for c in glyphs {
        let (x, w) = bounds(c.first, c.stop, c);
        let shift = first.clearance - c.clearance;
        let (a, b) = (x + shift - origin, x + w + shift - origin);
        let (a, b) = if reverse {
            (width - b, width - a)
        } else {
            (a, b)
        };
        let left = previous.max((a / width).min(1.));
        previous = left.max((b / width).min(1.));
        slots.push([left, previous]);
    }
    let count = slots.len() as f64;
    let position = |p: f64| {
        if p <= 0. || p >= 1. {
            return p;
        }
        let step = p * count;
        let i = step.ceil() as usize - 1;
        let [left, right] = slots[i];
        left + (right - left) * (step - i as f64)
    };
    let mut output = Vec::new();
    for (i, &[start, end, a, b]) in parts.iter().enumerate() {
        let mut times = vec![end];
        let duration = end - start;
        for j in 1..slots.len() {
            let fraction = j as f64 / count;
            if b > a && (a..=b).contains(&fraction) {
                let handoff = start + duration * (fraction - a) / (b - a);
                let tick = (handoff * 100. + 1e-9).floor();
                times.extend(
                    [tick / 100., (tick + 1.) / 100.]
                        .into_iter()
                        .filter(|&t| start < t && t < end),
                );
            }
        }
        times.sort_unstable_by(f64::total_cmp);
        times.dedup();
        let (mut at, mut entry) = (start, position(a));
        for t in times {
            let progress = if t == end {
                b
            } else {
                a + (b - a) * (t - start) / duration
            };
            let release = position(progress);
            output.push((i, at, t, entry, release));
            (at, entry) = (t, release);
        }
    }
    Ok(output)
}
