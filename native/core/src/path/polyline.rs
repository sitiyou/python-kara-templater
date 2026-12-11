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


pub(super) fn read(bytes: &[u8]) -> Result<Vec<Point>> {
    if bytes.is_empty() || !bytes.len().is_multiple_of(16) {
        return Err("polyline requires coordinate pairs");
    }
    let mut r = crate::hook_index::Reader(bytes);
    std::iter::from_fn(|| (!r.0.is_empty()).then(|| Point::read(&mut r))).collect()
}



