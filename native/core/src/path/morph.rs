//! Pair authored cubic curves, then index their swept edges by row.
use super::{Contour, Point, Result, Segment};

pub(crate) struct Geometry {
    pub bounds: [f64; 4],
    pub data: Vec<f32>,
}

type Cubic = [Point; 4];

pub(crate) fn shape_signature(path: &[Contour]) -> Option<Vec<i32>> {
    let [x, y, width, height] = super::bounds(path);
    let span = width.max(height);
    if !span.is_finite() || span <= 0. {
        return None;
    }
    // Normalize translation and uniform scale, retaining pen commands and order.
    let point = |Point(px, py)| {
        [
            ((px - x) / span * 1000.).round() as i32,
            ((py - y) / span * 1000.).round() as i32,
        ]
    };
    let mut signature = Vec::new();
    for contour in path {
        signature.push(if contour.closed { -1 } else { -2 });
        signature.extend(point(contour.start));
        for segment in &contour.segments {
            match *segment {
                Segment::Line(p) => {
                    signature.push(-3);
                    signature.extend(point(p));
                }
                Segment::Cubic(points) => {
                    signature.push(-4);
                    signature.extend(points.into_iter().flat_map(point));
                }
            }
        }
    }
    Some(signature)
}

#[cfg(test)]
#[test]
fn shape_signature_normalizes_translation_and_uniform_scale() {
    let shape = |x, y, width, height| Contour {
        start: Point(x, y),
        segments: vec![
            Segment::Line(Point(x + width, y)),
            Segment::Cubic([Point(x + width, y + height), Point(x, y + height), Point(x, y)]),
        ],
        closed: true,
    };
    let key = |contour| shape_signature(&[contour]).unwrap();
    assert_eq!(key(shape(0., 0., 2., 1.)), key(shape(-5., 12., 6., 3.)));
    assert_ne!(key(shape(0., 0., 2., 1.)), key(shape(-5., 12., 6., 4.)));
}

fn split([a, b, c, d]: Cubic, t: f64) -> (Cubic, Cubic) {
    let (ab, bc, cd) = (a.lerp(b, t), b.lerp(c, t), c.lerp(d, t));
    let (abc, bcd) = (ab.lerp(bc, t), bc.lerp(cd, t));
    let mid = abc.lerp(bcd, t);
    ([a, ab, abc, mid], [mid, bcd, cd, d])
}

fn line(a: Point, b: Point) -> Cubic {
    [a, a.lerp(b, 1. / 3.), a.lerp(b, 2. / 3.), b]
}

fn curves(contour: Option<&Contour>, last: Point) -> Result<Vec<Cubic>> {
    let Some(c) = contour else {
        return Ok(vec![[last; 4]]);
    };
    if !c.closed {
        return Err("path morph requires closed contours");
    }
    if c.segments.len() > 65535 {
        return Err("path morph exceeds vertex budget");
    }
    let mut out = Vec::with_capacity(c.segments.len() + 1);
    let mut a = c.start;
    for segment in &c.segments {
        let curve = match *segment {
            Segment::Line(b) => line(a, b),
            Segment::Cubic([b, c, d]) => [a, b, c, d],
        };
        a = curve[3];
        out.push(curve);
    }
    if a != c.start {
        out.push(line(a, c.start));
    }
    while out.len() > 1 && out.last().is_some_and(|p| p.iter().all(|v| *v == p[0])) {
        out.pop();
    }
    Ok(out)
}

// Use the same distribution as VMobject.insert_n_curves_to_point_list.
// Splitting a cubic preserves its trace and the author's choice of first anchor.
fn remap(curves: Vec<Cubic>, n: usize) -> Vec<Cubic> {
    let m = curves.len();
    if m == n {
        return curves;
    }
    let mut out = Vec::with_capacity(n);
    for (i, mut curve) in curves.into_iter().enumerate() {
        let pieces = ((i + 1) * n).div_ceil(m) - (i * n).div_ceil(m);
        for remaining in (2..=pieces).rev() {
            let (head, tail) = split(curve, 1. / remaining as f64);
            out.push(head);
            curve = tail;
        }
        out.push(curve);
    }
    out
}

fn vertex(a: Point, b: Point) -> [f32; 4] {
    [a.0 as f32, a.1 as f32, b.0 as f32, b.1 as f32]
}

// Bound parameter-space error, including cubics whose collinear handles change
// their speed. Shared subdivision then bounds every interpolated cubic as well.
fn flat([a, b, c, d]: Cubic) -> bool {
    let [_, u, v, _] = line(a, d);
    (b.0 - u.0)
        .hypot(b.1 - u.1)
        .max((c.0 - v.0).hypot(c.1 - v.1))
        <= 0.15
}

fn flatten(a: Cubic, b: Cubic, ring: &mut Vec<[f32; 4]>, budget: usize, depth: u32) -> Result<()> {
    if ring.len() >= budget || depth > 32 {
        return Err("path morph exceeds vertex budget");
    }
    if flat(a) && flat(b) {
        ring.push(vertex(a[3], b[3]));
        return Ok(());
    }
    let (al, ar) = split(a, 0.5);
    let (bl, br) = split(b, 0.5);
    flatten(al, bl, ring, budget, depth + 1)?;
    flatten(ar, br, ring, budget, depth + 1)
}

pub(crate) fn prepare(
    a: &[Contour],
    b: &[Contour],
    duration: f32,
    easing: u32,
    padding: f32,
) -> Result<Geometry> {
    if a.is_empty() && b.is_empty() {
        return Err("path morph needs a visible endpoint");
    }
    let last_a = a.last().map_or(Point(0., 0.), |c| c.start);
    let last_b = b.last().map_or(Point(0., 0.), |c| c.start);
    let mut rings = Vec::new();
    let mut budget = 65536;
    let (mut left, mut top, mut right, mut bottom) = (
        f64::INFINITY,
        f64::INFINITY,
        f64::NEG_INFINITY,
        f64::NEG_INFINITY,
    );
    for i in 0..a.len().max(b.len()) {
        let source = curves(a.get(i), last_a)?;
        let target = curves(b.get(i), last_b)?;
        let n = source.len().max(target.len());
        if n >= budget {
            return Err("path morph exceeds vertex budget");
        }
        let mut ring = vec![vertex(source[0][0], target[0][0])];
        for (p, q) in remap(source, n).into_iter().zip(remap(target, n)) {
            flatten(p, q, &mut ring, budget, 0)?;
        }
        budget -= ring.len();
        for &[ax, ay, bx, by] in &ring {
            left = left.min(ax.min(bx) as f64);
            right = right.max(ax.max(bx) as f64);
            top = top.min(ay.min(by) as f64);
            bottom = bottom.max(ay.max(by) as f64);
        }
        rings.push(ring);
    }

    let pad = f64::from(padding).ceil() + 1.;
    let (x, y) = (left.floor() - pad, top.floor() - pad);
    let (width, height) = (right.ceil() + pad - x, bottom.ceil() + pad - y);
    if ![width, height]
        .iter()
        .all(|&n| n >= 1. && n <= f64::from(u32::MAX))
    {
        return Err("invalid path morph bounds");
    }
    let rows = (height / 16.).ceil().clamp(1., 64.) as usize;
    let inv_step = rows as f32 / height as f32;
    let mut bins = vec![Vec::new(); rows];
    let mut data = vec![duration, easing as f32, y as f32, inv_step, rows as f32];
    let directory = data.len();
    data.resize(directory + rows + 1, 0.);
    let row = |v: f32| (((v - y as f32) * inv_step).floor() as usize).min(rows - 1);
    for ring in rings {
        let start = data.len();
        for v in &ring {
            data.extend(v);
        }
        for (i, edge) in ring.windows(2).enumerate() {
            let ys = [edge[0][1], edge[0][3], edge[1][1], edge[1][3]];
            let lo = ys.into_iter().fold(f32::INFINITY, f32::min);
            let hi = ys.into_iter().fold(f32::NEG_INFINITY, f32::max);
            for bin in &mut bins[row(lo - padding - 0.5)..=row(hi + padding + 0.5)] {
                bin.push((start + 4 * i) as f32);
            }
        }
    }
    for (i, bin) in bins.into_iter().enumerate() {
        data[directory + i] = data.len() as f32;
        data.extend(bin);
    }
    data[directory + rows] = data.len() as f32;
    Ok(Geometry {
        bounds: [x, y, width, height],
        data,
    })
}
