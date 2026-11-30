//! Nonzero winding polygon booleans. Strip edges cancel before stitching closed contours.
use super::{edit::polygon, polyline, Contour, Flatten, Point, Result, Segment};
use std::collections::{BTreeSet, HashMap};

#[derive(Clone, Copy)]
struct Edge {
    a: Point,
    b: Point,
    operand: usize,
}
impl Edge {
    fn x(self, y: f64) -> f64 {
        self.a.0 + (self.b.0 - self.a.0) * ((y - self.a.1) / (self.b.1 - self.a.1))
    }
}
struct Work(u64);
impl Work {
    fn charge(&mut self, n: u64) -> Result<()> {
        self.0 = self
            .0
            .checked_sub(n)
            .ok_or("path boolean work budget exceeded")?;
        Ok(())
    }
}
fn difference(a: Point, b: Point) -> Point {
    Point(a.0 - b.0, a.1 - b.1)
}
fn cross(a: Point, b: Point) -> f64 {
    a.0 * b.1 - a.1 * b.0
}
fn dot(a: Point, b: Point) -> f64 {
    a.0 * b.0 + a.1 * b.1
}
fn key(p: Point) -> [u64; 2] {
    [p.0, p.1].map(|v| if v == 0. { 0 } else { v.to_bits() })
}

fn input(paths: [&[Contour]; 2], tol: f64, limit: usize) -> Result<(Vec<Edge>, Vec<f64>)> {
    let controls: usize = paths
        .iter()
        .flat_map(|p| p.iter())
        .map(|c| {
            1 + c
                .segments
                .iter()
                .map(|s| if matches!(s, Segment::Line(_)) { 1 } else { 3 })
                .sum::<usize>()
        })
        .sum();
    if controls > limit {
        return Err("path boolean input point budget exceeded");
    }
    let (mut edges, mut levels, mut count) = (Vec::new(), Vec::new(), 0);
    for (operand, path) in paths.into_iter().enumerate() {
        for c in path {
            if !c.closed {
                return Err("path booleans require closed contours");
            }
            let pts = Flatten::contour(c, tol, limit, false)?;
            count += pts.len() - usize::from(pts.first() == pts.last());
            if count > limit {
                return Err("path boolean flattened input point budget exceeded");
            }
            levels.extend(pts.iter().map(|p| p.1));
            edges.extend(pts.windows(2).filter(|w| w[0].1 != w[1].1).map(|w| Edge {
                a: w[0],
                b: w[1],
                operand,
            }));
        }
    }
    Ok((edges, levels))
}
fn crossings(edges: &[Edge], levels: &mut Vec<f64>, work: &mut Work) -> Result<()> {
    let n = edges.len() as u64;
    work.charge(n * n.saturating_sub(1) / 2)?;
    for (i, e) in edges.iter().enumerate() {
        let r = difference(e.b, e.a);
        for f in &edges[i + 1..] {
            let s = difference(f.b, f.a);
            let d = cross(r, s);
            if !d.is_finite() {
                return Err("geometry and animation values must be finite");
            }
            if d == 0. {
                continue;
            }
            let offset = difference(f.a, e.a);
            let (t, u) = (cross(offset, s) / d, cross(offset, r) / d);
            if t > 0. && t < 1. && u > 0. && u < 1. {
                levels.push(e.a.1 + t * r.1);
            }
        }
    }
    levels.sort_by(f64::total_cmp);
    levels.dedup();
    Ok(())
}

struct StripEdges {
    sides: Vec<(Point, Point)>,
    rows: Vec<(f64, Vec<(f64, i32)>)>,
    row_ids: HashMap<u64, usize>,
    scratch: usize,
}
impl StripEdges {
    fn row(&mut self, y: f64) -> &mut Vec<(f64, i32)> {
        let at = *self.row_ids.entry(key(Point(y, 0.))[0]).or_insert_with(|| {
            self.rows.push((y, Vec::new()));
            self.rows.len() - 1
        });
        &mut self.rows[at].1
    }
    fn strip(
        &mut self,
        left: Edge,
        right: Edge,
        top: f64,
        bottom: f64,
        limit: usize,
    ) -> Result<()> {
        self.scratch += 6;
        if self.scratch > limit.saturating_mul(8) {
            return Err("path boolean intermediate point budget exceeded");
        }
        let point = |edge: Edge, y: f64| {
            Point(
                crate::timeline::round_decimal(edge.x(y), 1e9, 8388608.),
                crate::timeline::round_decimal(y, 1e9, 8388608.),
            )
        };
        let (lt, rt, lb, rb) = (
            point(left, top),
            point(right, top),
            point(left, bottom),
            point(right, bottom),
        );
        if [lt, rt, lb, rb]
            .iter()
            .any(|p| !p.0.is_finite() || !p.1.is_finite())
        {
            return Err("geometry and animation values must be finite");
        }
        self.sides.extend([(rt, rb), (lb, lt)]);
        self.row(lt.1).extend([(lt.0, 1), (rt.0, -1)]);
        self.row(lb.1).extend([(lb.0, -1), (rb.0, 1)]);
        Ok(())
    }
    fn finish(mut self, work: &mut Work) -> Result<Vec<(Point, Point)>> {
        for (y, mut row) in self.rows {
            work.charge(row.len() as u64)?;
            row.sort_by(|a, b| a.0.total_cmp(&b.0));
            let (mut winding, mut start) = (0i32, 0.);
            let mut changes = row.into_iter().peekable();
            while let Some((x, delta)) = changes.next() {
                let previous = winding;
                winding += delta;
                while let Some((_, delta)) = changes.next_if(|v| v.0 == x) {
                    winding += delta;
                }
                if previous.signum() != winding.signum() {
                    let (a, b) = (Point(start, y), Point(x, y));
                    if previous != 0 {
                        self.sides.push(if previous > 0 { (a, b) } else { (b, a) });
                    }
                    if winding != 0 {
                        start = x;
                    }
                }
            }
        }
        Ok(self.sides)
    }
}
fn simplify(mut points: Vec<Point>, work: &mut Work) -> Result<Vec<Point>> {
    while points.len() >= 3 {
        let n = points.len();
        work.charge(n as u64)?;
        let kept: Vec<_> = (0..n)
            .filter_map(|i| {
                let (a, b, c) = (points[(i + n - 1) % n], points[i], points[(i + 1) % n]);
                let (ac, ab, bc) = (difference(c, a), difference(b, a), difference(c, b));
                let len = ac.0.hypot(ac.1);
                (!(len > 0. && cross(ac, ab).abs() <= len * 1e-8 && dot(ab, bc) >= 0.)).then_some(b)
            })
            .collect();
        if kept.len() == n {
            return Ok(points);
        }
        points = kept;
    }
    Ok(Vec::new())
}
fn stitch(sides: Vec<(Point, Point)>, limit: usize, work: &mut Work) -> Result<Vec<Contour>> {
    let mut keys = HashMap::new();
    let mut net = Vec::<(Point, Point, i32)>::new();
    for (a, b) in sides {
        if a == b {
            continue;
        }
        let (a, b, d) = if (a.0, a.1) < (b.0, b.1) {
            (a, b, 1)
        } else {
            (b, a, -1)
        };
        let i = *keys.entry((key(a), key(b))).or_insert_with(|| {
            net.push((a, b, 0));
            net.len() - 1
        });
        net[i].2 += d;
    }
    let edges: Vec<_> = net
        .into_iter()
        .filter(|v| v.2 != 0)
        .map(|(a, b, d)| if d > 0 { (a, b) } else { (b, a) })
        .collect();
    let mut outgoing = HashMap::<_, Vec<usize>>::new();
    for (i, (a, _)) in edges.iter().enumerate() {
        outgoing.entry(key(*a)).or_default().push(i);
    }
    let mut unused: BTreeSet<_> = (0..edges.len()).collect();
    let (mut result, mut total) = (Vec::new(), 0);
    while let Some(&first) = unused.first() {
        let start = edges[first].0;
        let mut points = vec![start];
        let mut i = first;
        loop {
            work.charge(1)?;
            unused.remove(&i);
            let (a, b) = edges[i];
            if b == start {
                break;
            }
            points.push(b);
            let direction = difference(b, a);
            let mut best = None;
            for &candidate in outgoing
                .get(&key(b))
                .into_iter()
                .flatten()
                .filter(|j| unused.contains(j))
            {
                let following = difference(edges[candidate].1, b);
                let turn = cross(direction, following).atan2(dot(direction, following));
                if best.is_none_or(|(_, old)| turn > old) {
                    best = Some((candidate, turn));
                }
            }
            i = best
                .ok_or("path boolean boundary cannot be stitched at numeric precision")?
                .0;
        }
        let points = simplify(points, work)?;
        if points.len() >= 3 {
            let relative: Vec<_> = points.iter().map(|&p| difference(p, points[0])).collect();
            if polyline::signed_area(&relative) != 0. {
                total += points.len();
                if total > limit {
                    return Err("path boolean result point budget exceeded");
                }
                result.push(polygon(points, true));
            }
        }
    }
    Ok(result)
}

pub(super) fn apply(
    paths: [&[Contour]; 2],
    operation: u32,
    tol: f64,
    limit: usize,
    budget: u32,
) -> Result<Vec<Contour>> {
    if tol <= 0. || limit < 3 || budget == 0 {
        return Err("path booleans need positive tolerance/work and max_points >= 3");
    }
    let (edges, mut levels) = input(paths, tol, limit)?;
    let mut work = Work(u64::from(budget));
    crossings(&edges, &mut levels, &mut work)?;
    let inside = |[a, b]: [i32; 2]| match operation {
        0 => a != 0 && b != 0,
        1 => a != 0 || b != 0,
        2 => a != 0 && b == 0,
        _ => (a != 0) != (b != 0),
    };
    let mut strips = StripEdges {
        sides: Vec::new(),
        rows: Vec::new(),
        row_ids: HashMap::new(),
        scratch: 0,
    };
    for y in levels.windows(2) {
        let (top, bottom) = (y[0], y[1]);
        let middle = (top + bottom) / 2.;
        work.charge(edges.len() as u64)?;
        if !(top < middle && middle < bottom) {
            continue;
        }
        let mut active: Vec<_> = edges
            .iter()
            .filter(|e| e.a.1.min(e.b.1) < middle && middle < e.a.1.max(e.b.1))
            .map(|e| (e.x(middle), *e))
            .collect();
        active.sort_by(|a, b| a.0.partial_cmp(&b.0).unwrap_or(std::cmp::Ordering::Equal));
        let mut ordering = active.into_iter().peekable();
        let mut winding = [0; 2];
        let mut left = None;
        while let Some((x, e)) = ordering.next() {
            work.charge(1)?;
            let before = inside(winding);
            for edge in std::iter::once(e).chain(std::iter::from_fn(|| {
                ordering.next_if(|v| (v.0 - x).abs() <= 1e-9).map(|v| v.1)
            })) {
                winding[edge.operand] += if edge.b.1 > edge.a.1 { 1 } else { -1 };
            }
            match (before, inside(winding)) {
                (false, true) => left = Some(e),
                (true, false) => strips.strip(
                    left.take().ok_or("unbalanced winding")?,
                    e,
                    top,
                    bottom,
                    limit,
                )?,
                _ => (),
            }
        }
        if inside(winding) {
            return Err("path boolean has an unbalanced winding boundary");
        }
    }
    stitch(strips.finish(&mut work)?, limit, &mut work)
}
