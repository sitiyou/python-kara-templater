//! Place an authored guide in script pixels and measure its visible curve.
use super::{Contour, Flatten, Point, Segment};

pub(crate) struct Placed {
    pub path: Vec<Contour>,
    pub ink: [f64; 4],
    pub advance: f64,
}

pub(crate) fn place(
    path: &[Contour],
    size: f64,
    baseline: f64,
    advance: f64,
) -> super::Result<Placed> {
    if path.is_empty()
        || !size.is_finite()
        || size <= 0.
        || !advance.is_finite()
        || advance < 0.
        || !(size * advance).is_finite()
        || !baseline.is_finite()
    {
        return Err("invalid vector guide size, advance, baseline or path");
    }
    let map = |p: Point| Point(p.0 * size, p.1 * size + baseline);
    let mut ink = [
        f64::INFINITY,
        f64::INFINITY,
        f64::NEG_INFINITY,
        f64::NEG_INFINITY,
    ];
    let mut transformed = Vec::with_capacity(path.len());
    for c in path {
        let mapped = Contour {
            start: map(c.start),
            closed: c.closed,
            segments: c
                .segments
                .iter()
                .map(|s| match *s {
                    Segment::Line(p) => Segment::Line(map(p)),
                    Segment::Cubic(pts) => Segment::Cubic(pts.map(map)),
                })
                .collect(),
        };
        for Point(x, y) in Flatten::contour(&mapped, 0.1, 4096, false)? {
            if !x.is_finite() || !y.is_finite() {
                return Err("nonfinite guide coordinate");
            }
            ink = [ink[0].min(x), ink[1].min(y), ink[2].max(x), ink[3].max(y)];
        }
        transformed.push(mapped);
    }
    ink[2] -= ink[0];
    ink[3] -= ink[1];
    Ok(Placed {
        path: transformed,
        ink,
        advance: (advance * size).round_ties_even().max(1.),
    })
}

pub(crate) fn project(path: &[Contour], slope: f64, pivot: f64) -> [f64; 2] {
    let (mut left, mut right) = (f64::INFINITY, f64::NEG_INFINITY);
    super::controls(path, |Point(x, y)| {
        let edge = x + slope * (y - pivot);
        left = left.min(edge);
        right = right.max(edge);
    });
    [left, right - left]
}

pub(super) fn packet(path: &[Contour], size: f64, params: &[u8]) -> super::Result<Vec<u8>> {
    let mut fields = params
        .chunks_exact(8)
        .map(|b| f64::from_le_bytes(b.try_into().unwrap()));
    if params.len() != 16 {
        return Err("invalid guide geometry parameters");
    }
    let placed = place(path, size, fields.next().unwrap(), fields.next().unwrap())?;
    let mut bytes = Vec::new();
    for v in placed.ink.into_iter().chain([placed.advance]) {
        bytes.extend(v.to_le_bytes());
    }
    bytes.extend(super::encode(&placed.path));
    Ok(bytes)
}
