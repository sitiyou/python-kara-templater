//! Arc-length queries, clipping and bevel strokes on flattened authoring paths.
use super::{Point, Result};

pub(super) fn distances(points: &[Point]) -> Vec<f64> {
    let mut lengths = Vec::with_capacity(points.len());
    lengths.push(0.);
    for w in points.windows(2) {
        lengths.push(lengths.last().unwrap() + (w[1].0 - w[0].0).hypot(w[1].1 - w[0].1));
    }
    lengths
}

pub(super) fn signed_area(points: &[Point]) -> f64 {
    // Accumulate the low-order terms as well: winding matters for very thin outlines.
    let (mut sum, mut correction) = (0f64, 0f64);
    for (a, b) in points.iter().zip(points.iter().cycle().skip(1)) {
        let v = a.0 * b.1 - a.1 * b.0;
        let total = sum + v;
        correction += if sum.abs() >= v.abs() {
            (sum - total) + v
        } else {
            (v - total) + sum
        };
        sum = total;
    }
    (sum + correction) / 2.
}

fn at(points: &[Point], lengths: &[f64], distance: f64) -> Point {
    let i = lengths.partition_point(|&d| d <= distance);
    if i == points.len() {
        return points[i - 1];
    }
    points[i - 1].lerp(
        points[i],
        (distance - lengths[i - 1]) / (lengths[i] - lengths[i - 1]),
    )
}

pub(super) fn sample(points: &[Point], n: usize) -> Result<Vec<Point>> {
    if n < 2 {
        return Err("geometry point budget must be an integer >= 2");
    }
    let lengths = distances(points);
    let end = *lengths.last().unwrap();
    let mut out = Vec::new();
    out.try_reserve_exact(n)
        .map_err(|_| "resampling point budget exceeded")?;
    out.extend((0..n).map(|i| at(points, &lengths, (i as f64 / (n - 1) as f64) * end)));
    Ok(out)
}

fn stroke(mut points: Vec<Point>, width: f64, limit: usize) -> Result<Vec<Point>> {
    if width <= 0. {
        return Err("stroke width must be positive");
    }
    points.dedup();
    if points.len() < 2 {
        return Ok(Vec::new());
    }
    if points.len() - 1 > limit / 4 {
        return Err("stroke outline point budget exceeded");
    }
    let mut left = Vec::new();
    let mut right = Vec::new();
    for edge in points.windows(2) {
        let (dx, dy) = (edge[1].0 - edge[0].0, edge[1].1 - edge[0].1);
        let t = width / (2. * dx.hypot(dy));
        for &Point(x, y) in edge {
            left.push(Point(x - dy * t, y + dx * t));
            right.push(Point(x + dy * t, y - dx * t));
        }
    }
    left.extend(right.into_iter().rev());
    Ok(left)
}

pub(super) fn read(bytes: &[u8]) -> Result<Vec<Point>> {
    if bytes.is_empty() || bytes.len() % 16 != 0 {
        return Err("polyline requires coordinate pairs");
    }
    let mut r = crate::hook_index::Reader(bytes);
    std::iter::from_fn(|| (!r.0.is_empty()).then(|| Point::read(&mut r))).collect()
}

// The measured representation is x, y, cumulative distance. Hosts keep it
// immutable so repeated point queries use one binary search without allocation.
fn measured(bytes: &[u8], op: u32, a: f64, b: f64, limit: usize) -> Result<Vec<f64>> {
    if bytes.is_empty() || bytes.len() % 24 != 0 {
        return Err("invalid measured polyline");
    }
    let value = |i: usize| f64::from_le_bytes(bytes[i * 8..i * 8 + 8].try_into().unwrap());
    let count = bytes.len() / 24;
    let point = |i| Point(value(3 * i), value(3 * i + 1));
    let d = |i| value(3 * i + 2);
    let length = d(count - 1);
    let sample = |fraction: f64| {
        let distance = fraction.clamp(0., 1.) * length;
        let (mut lo, mut hi) = (0, count);
        while lo < hi {
            let mid = lo + (hi - lo) / 2;
            if d(mid) <= distance {
                lo = mid + 1
            } else {
                hi = mid
            };
        }
        if lo == 0 {
            return point(0);
        }
        if lo == count {
            return point(lo - 1);
        }
        point(lo - 1).lerp(point(lo), (distance - d(lo - 1)) / (d(lo) - d(lo - 1)))
    };
    let mut out = Vec::new();
    match op {
        1 => out.push(sample(a)),
        2 | 3 => {
            if a > b {
                return Err("polyline interval is reversed");
            }
            let (start, end) = (a.clamp(0., 1.) * length, b.clamp(0., 1.) * length);
            if op == 2 {
                // Prefix retains all vertices preceding its interpolated endpoint.
                out.extend((0..count).take_while(|&i| d(i) <= end).map(point));
            } else {
                out.push(sample(a));
                out.extend(
                    (0..count)
                        .filter(|&i| start < d(i) && d(i) < end)
                        .map(point),
                );
            }
            out.push(sample(b));
            out.dedup();
        }
        4 => {
            if limit < 2 {
                return Err("resampling requires at least two points");
            }
            out.try_reserve_exact(limit)
                .map_err(|_| "resampling point budget exceeded")?;
            out.extend((0..limit).map(|i| sample(i as f64 / (limit - 1) as f64)));
        }
        _ => return Err("unknown polyline operation"),
    }
    Ok(out.into_iter().flat_map(|p| [p.0, p.1]).collect())
}

fn compute(bytes: &[u8], op: u32, a: f64, b: f64, limit: usize) -> Result<Vec<f64>> {
    if !a.is_finite() || !b.is_finite() {
        return Err("geometry and animation values must be finite");
    }
    match op {
        0 => {
            let points = read(bytes)?;
            let lengths = distances(&points);
            Ok(points
                .into_iter()
                .zip(lengths)
                .flat_map(|(p, d)| [p.0, p.1, d])
                .collect())
        }
        5 => Ok(vec![signed_area(&read(bytes)?)]),
        6 => Ok(stroke(read(bytes)?, a, limit)?
            .into_iter()
            .flat_map(|p| [p.0, p.1])
            .collect()),
        _ => measured(bytes, op, a, b, limit),
    }
}

/// # Safety
/// Input is a slice of packed 2D points or measured points; free the result using kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_polyline(
    ptr: *const u8,
    len: usize,
    out: *mut usize,
    op: u32,
    a: f64,
    b: f64,
    limit: u32,
) -> *mut u8 {
    super::numbers(
        compute(
            std::slice::from_raw_parts(ptr, len),
            op,
            a,
            b,
            limit as usize,
        ),
        &mut *out,
    )
}
