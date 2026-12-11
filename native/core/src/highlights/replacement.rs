//! Transfer a timed fragment to another measured run, including rests and repeat resets.
use serde::Deserialize;
use std::slice;

#[derive(Deserialize)]
struct Clock {
    fragment: [f64; 2],
    passes: Vec<(f64, f64, f64, f64, u64)>,
    #[serde(default)]
    delay: f64,
    #[serde(default)]
    reverse: bool,
}

impl Clock {
    fn points(self) -> Result<Vec<[f64; 2]>, String> {
        let [left, right] = self.fragment;
        if left >= right || self.passes.is_empty() {
            return Err("replacement sweep range needs one timed highlight".into());
        }
        let mut points = Vec::<[f64; 2]>::new();
        let mut round = self.passes[0].4;
        let mut previous_end = 0.;
        for (start, end, lo, hi, next_round) in self.passes {
            if start < previous_end || end < start || hi < lo || next_round < round {
                return Err("invalid replacement sweep pass".into());
            }
            previous_end = end;
            if next_round != round {
                if let Some(&[_, last]) = points.last() {
                    add(&mut points, [start + self.delay, last]);
                    add(&mut points, [start + self.delay, 0.]);
                }
                round = next_round;
            }
            let a = left.max(lo);
            let b = right.min(hi);
            if a >= b {
                continue;
            }
            let (edges, from, to) = if self.reverse {
                ([b, a], hi, lo)
            } else {
                ([a, b], lo, hi)
            };
            for x in edges {
                let t = if start == end {
                    start
                } else {
                    start + ((x - from) / (to - from)) * (end - start)
                };
                let distance = if self.reverse { right - x } else { x - left };
                add(&mut points, [t + self.delay, distance / (right - left)]);
            }
        }
        if points.is_empty() {
            return Err("replacement sweep range has no timed coverage".into());
        }
        if points.iter().flatten().any(|v| !v.is_finite())
            || points.windows(2).any(|w| w[0][0] > w[1][0])
        {
            return Err("invalid replacement sweep clock".into());
        }
        Ok(points)
    }
}

fn add(points: &mut Vec<[f64; 2]>, point: [f64; 2]) {
    let n = points.len();
    if points.last() == Some(&point) {
        return;
    }
    if n >= 2 && points[n - 2][0] == point[0] {
        points[n - 1] = point;
    } else {
        points.push(point);
    }
}

/// # Safety
/// Input spans len bytes of JSON. Free the returned status and JSON with kara_free_bytes.
#[unsafe(no_mangle)]
unsafe extern "C" fn kara_replacement_clock(
    ptr: *const u8,
    len: usize,
    size: &mut usize,
) -> *mut u8 {
    let result = serde_json::from_slice::<Clock>(unsafe { slice::from_raw_parts(ptr, len) })
        .map_err(|e| e.to_string())
        .and_then(Clock::points);
    crate::ass::response(result, size)
}

fn project(
    data: &[f64],
    ink_count: usize,
    glyph_count: usize,
    reverse: bool,
) -> Result<Vec<f64>, &'static str> {
    let &[slope, padding, ref records @ ..] = data else {
        return Err("missing replacement geometry");
    };
    if ink_count == 0 || glyph_count == 0 || padding < 0. || !data.iter().all(|x| x.is_finite()) {
        return Err("invalid replacement geometry");
    }
    let (inks, records) = records
        .split_at_checked(ink_count.checked_mul(4).ok_or("ink count overflow")?)
        .ok_or("invalid ink records")?;
    let (glyphs, points) = records
        .split_at_checked(glyph_count.checked_mul(7).ok_or("glyph count overflow")?)
        .ok_or("invalid glyph records")?;
    if points.is_empty() || points.len() % 2 != 0 {
        return Err("invalid replacement clock");
    }
    let mut last = f64::NEG_INFINITY;
    for p in points.chunks_exact(2) {
        if p[0] < last || !(0.0..=1.0).contains(&p[1]) {
            return Err("invalid replacement clock");
        }
        last = p[0];
    }
    let (mut left, mut right) = (f64::INFINITY, f64::NEG_INFINITY);
    for rect in inks.chunks_exact(4) {
        let [l, t, r, b] = <[f64; 4]>::try_from(rect).unwrap();
        if r < l || b < t {
            return Err("invalid replacement ink bounds");
        }
        left = left.min(l + (slope * t).min(slope * b));
        right = right.max(r + (slope * t).max(slope * b));
    }
    if reverse {
        (left, right) = (-right, -left);
    }
    left -= padding;
    right += padding;
    let sign = if reverse { -1. } else { 1. };
    let length = points
        .len()
        .checked_add(2)
        .and_then(|n| n.checked_mul(glyph_count))
        .ok_or("too many replacement keys")?;
    let mut out = Vec::new();
    out.try_reserve_exact(length)
        .map_err(|_| "too many replacement keys")?;
    for g in glyphs.chunks_exact(7) {
        out.extend([sign * (g[0] + slope * g[1]), sign * (g[2] + slope * g[3])]);
    }
    for g in glyphs.chunks_exact(7) {
        let offset = sign * (g[4] + slope * g[5]);
        for p in points.chunks_exact(2) {
            out.extend([p[0] - g[6], left + (right - left) * p[1] - offset]);
        }
    }
    if !out.iter().all(|v| v.is_finite()) {
        return Err("replacement projection overflow");
    }
    Ok(out)
}

/// # Safety
/// Input spans len aligned doubles: slope, padding, ink rectangles, affine glyphs with
/// time origin, then clock pairs. Free the returned axes and paint keys with kara_free_bytes.
#[unsafe(no_mangle)]
unsafe extern "C" fn kara_replacement_paint(
    ptr: *const f64,
    len: usize,
    inks: usize,
    glyphs: usize,
    reverse: u32,
    size: &mut usize,
) -> *mut u8 {
    crate::scanline::encoded(
        project(unsafe { slice::from_raw_parts(ptr, len) }, inks, glyphs, reverse != 0),
        size,
    )
}
