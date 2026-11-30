//! Nonzero-winding antialiased coverage for the Hook mask atlas.
//! Curve stepping, offset joins and fixed-point coverage follow Anti-Grain
//! Geometry 2.2, Copyright (C) 2002-2004 Maxim Shemanarev.
//! Permission to copy, use, modify, sell and distribute this software
//! is granted provided this copyright notice appears in all copies.
//! This software is provided "as is" without express or implied warranty,
//! and with no claim as to its suitability for any purpose.
use super::{read_path, Contour, Point, Result, Segment};
use std::slice;

impl Point {
    fn distance(self, other: Self) -> f64 {
        let (x, y) = (self.0 - other.0, self.1 - other.1);
        (x * x + y * y).sqrt()
    }
    pub(super) fn lerp(self, end: Self, t: f64) -> Self {
        Self(self.0 + (end.0 - self.0) * t, self.1 + (end.1 - self.1) * t)
    }
}

fn cubic(points: &mut Vec<Point>, start: Point, controls: [Point; 3]) {
    let [b, c, end] = controls;
    let length = start.distance(b) + b.distance(c) + c.distance(end);
    let steps = ((length * 0.25) as usize).max(2);
    let h = 1. / steps as f64;
    let (h2, h3) = (h * h, h * h * h);
    let difference = |a, b, c, d| {
        let second = a - b * 2. + c;
        let third = (b - c) * 3. - a + d;
        [
            (b - a) * (3. * h) + second * (3. * h2) + third * h3,
            second * (6. * h2) + third * (6. * h3),
            third * (6. * h3),
        ]
    };
    let mut dx = difference(start.0, b.0, c.0, end.0);
    let mut dy = difference(start.1, b.1, c.1, end.1);
    let mut p = start;
    for _ in 1..steps {
        p.0 += dx[0];
        p.1 += dy[0];
        points.push(p);
        dx[0] += dx[1];
        dx[1] += dx[2];
        dy[0] += dy[1];
        dy[1] += dy[2];
    }
    points.push(end);
}

// The established filled silhouette uses a quarter-pixel offset on each
// contour. Preserve the miter cap at acute glyph corners.
fn outline(points: &[Point], emit: &mut impl FnMut(Point)) {
    let n = points.len();
    if n < 3 {
        return;
    }
    let cross = |a: Point, b: Point| a.0 * b.1 - a.1 * b.0;
    let area: f64 = (0..n).map(|i| cross(points[i], points[(i + 1) % n])).sum();
    let width = if area > 0. { 0.25 } else { -0.25 };
    let offset = |a: Point, b: Point| {
        let length = a.distance(b);
        Point(width * (b.1 - a.1) / length, -width * (b.0 - a.0) / length)
    };
    let add = |a: Point, b: Point| Point(a.0 + b.0, a.1 + b.1);
    let sub = |a: Point, b: Point| Point(a.0 - b.0, a.1 - b.1);
    for i in 0..n {
        let (prev, current, next) = (points[(i + n - 1) % n], points[i], points[(i + 1) % n]);
        let (u, v) = (offset(prev, current), offset(current, next));
        let (a, b, c, d) = (add(prev, u), add(current, u), add(current, v), add(next, v));
        let den = cross(sub(b, a), sub(d, c));
        if den.abs() < 1e-8 {
            emit(b);
            continue;
        }
        let num = (a.1 - c.1) * (d.0 - c.0) - (a.0 - c.0) * (d.1 - c.1);
        let at = a.lerp(b, num / den);
        let distance = current.distance(at);
        if distance > 1. {
            emit(b.lerp(at, 1. / distance));
            emit(c.lerp(at, 1. / distance));
        } else {
            emit(at);
        }
    }
}

// Split a directed edge at pixel boundaries along one axis. Rounding the
// crossing down in 24.8 coordinates matches the scan converter's integer DDA.
fn split(a: i64, b: i64, c: i64, d: i64, mut piece: impl FnMut(i64, i64, i64, i64, i64)) {
    let (mut cell, last) = (a >> 8, b >> 8);
    let (mut frac, mut other) = (a & 255, c);
    if cell != last {
        let step = (b - a).signum();
        let edge = if step > 0 { 256 } else { 0 };
        while cell != last {
            let boundary = (cell << 8) + edge;
            let next = c + ((boundary - a).abs() * (d - c)).div_euclid((b - a).abs());
            piece(cell, frac, other, edge, next);
            other = next;
            frac = 256 - edge;
            cell += step;
        }
    }
    piece(cell, frac, other, b & 255, d);
}

#[derive(Clone, Copy)]
struct Cell {
    x: i32,
    cover: i32,
    area: i32,
}

struct Scanlines {
    rows: Vec<Vec<Cell>>,
    width: usize,
}
impl Scanlines {
    fn edge(&mut self, a: Point, b: Point) {
        let fixed = |v: f64| (v * 256.) as i64;
        split(
            fixed(a.1),
            fixed(b.1),
            fixed(a.0),
            fixed(b.0),
            |row, y1, x1, y2, x2| {
                if y1 == y2 {
                    return;
                }
                let Some(cells) = self.rows.get_mut(row as usize) else {
                    return;
                };
                split(x1, x2, y1, y2, |x, fx, ay, tx, by| {
                    let cover = (by - ay) as i32;
                    if cover != 0 && x < self.width as i64 {
                        cells.push(Cell {
                            x: x.max(0) as i32,
                            cover,
                            area: if x < 0 { 0 } else { (fx + tx) as i32 * cover },
                        });
                    }
                });
            },
        );
    }
    fn fill(self, pixels: &mut [u8]) {
        let value = |area: i64| {
            let alpha = (area >> 9).unsigned_abs().min(255);
            if alpha == 255 {
                255
            } else {
                ((alpha * 255 * 255) >> 16) as u8
            }
        };
        for (cells, row) in self
            .rows
            .into_iter()
            .zip(pixels.chunks_exact_mut(self.width))
        {
            let mut cells = cells;
            cells.sort_unstable_by_key(|c| c.x);
            let mut previous = 0;
            let mut cover = 0i64;
            for group in cells.chunk_by(|a, b| a.x == b.x) {
                let x = group[0].x as usize;
                if cover != 0 {
                    row[previous..x].fill(value(cover << 9));
                }
                let mut area = 0i64;
                for c in group {
                    cover += i64::from(c.cover);
                    area += i64::from(c.area);
                }
                row[x] = value((cover << 9) - area);
                previous = x + 1;
            }
            if cover != 0 {
                row[previous..].fill(value(cover << 9));
            }
        }
    }
}

pub(super) fn raster(
    path: &[Contour],
    left: f64,
    top: f64,
    w: usize,
    h: usize,
    budget: usize,
) -> Result<Vec<u8>> {
    let count = w
        .checked_mul(h)
        .filter(|&n| n > 0 && n <= budget && n < isize::MAX as usize)
        .ok_or("glyph raster pixel budget exceeded")?;
    // Geometry arrives in its allocated ink box, including room for stroke,
    // blur and sweep. Reject unrelated off-canvas geometry before stepping.
    let local = |p: Point| {
        let p = Point(p.0 - left, p.1 - top);
        if !(0. ..=w as f64).contains(&p.0) || !(0. ..=h as f64).contains(&p.1) {
            return Err("path outside glyph raster bounds");
        }
        Ok(p)
    };
    let mut scan = Scanlines {
        width: w,
        rows: vec![Vec::new(); h],
    };
    for contour in path {
        let mut prev = local(contour.start)?;
        let mut points = vec![prev];
        for segment in &contour.segments {
            match segment {
                Segment::Line(end) => points.push(local(*end)?),
                Segment::Cubic([a, b, c]) => {
                    cubic(&mut points, prev, [local(*a)?, local(*b)?, local(*c)?])
                }
            }
            prev = *points.last().unwrap();
        }
        points.dedup_by(|a, b| a.distance(*b) <= 1e-14);
        if points.len() > 1 && points[0].distance(*points.last().unwrap()) <= 1e-14 {
            points.pop();
        }
        let mut first = None;
        let mut last = None;
        outline(&points, &mut |p| {
            if let Some(prev) = last {
                scan.edge(prev, p);
            } else {
                first = Some(p);
            }
            last = Some(p);
        });
        if let (Some(last), Some(first)) = (last, first) {
            scan.edge(last, first);
        }
    }
    let mut bytes = vec![0; count + 1];
    scan.fill(&mut bytes[1..]);
    Ok(bytes)
}

/// # Safety
/// ptr spans len bytes encoded as kara_path contours. out receives the length
/// of the owned status-prefixed coverage image, released with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_raster_fill(
    ptr: *const u8,
    len: usize,
    out: *mut usize,
    left: f64,
    top: f64,
    w: u32,
    h: u32,
    budget: u32,
) -> *mut u8 {
    let data = read_path(slice::from_raw_parts(ptr, len))
        .and_then(|path| raster(&path, left, top, w as usize, h as usize, budget as usize))
        .unwrap_or_else(|e| {
            let mut data = vec![1];
            data.extend(e.as_bytes());
            data
        });
    *out = data.len();
    Box::into_raw(data.into_boxed_slice()) as *mut u8
}
