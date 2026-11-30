//! FreeType nonzero grayscale coverage for strokes with unsigned contour endpoints.
//! Adapted from ftgrays.c under the FreeType Project License.
//! Copyright (C) 2000-2026 David Turner, Robert Wilhelm, and Werner Lemberg.
use super::{
    round::{split, Grid},
    Result, StrokeOutline,
};
use std::collections::BTreeMap;

#[derive(Default)]
struct Cell {
    cover: i32,
    area: i32,
}
struct Raster {
    rows: Vec<BTreeMap<i64, Cell>>,
    width: usize,
}

impl Raster {
    fn integrate(&mut self, x: i64, y: i64, dy: i64, sum_x: i64) {
        if dy == 0 || x >= self.width as i64 {
            return;
        }
        if let Some(row) = self.rows.get_mut(y as usize) {
            let cell = row.entry(x.max(-1)).or_default();
            cell.cover = cell.cover.wrapping_add(dy as i32);
            cell.area = cell.area.wrapping_add((dy * sum_x) as i32);
        }
    }

    // Walk a directed edge on the 24.8 pixel grid. FreeType uses reciprocal
    // multiplication to round crossings identically in both travel directions.
    fn line(&mut self, a: Grid, b: Grid) {
        let (mut y, last_y) = (a.1 >> 8, b.1 >> 8);
        let height = self.rows.len() as i64;
        if a.1 == b.1 || (y < 0 && last_y < 0) || (y >= height && last_y >= height) {
            return;
        }
        let (mut x, last_x) = (a.0 >> 8, b.0 >> 8);
        let (mut fx, mut fy) = (a.0 & 255, a.1 & 255);
        let Grid(dx, dy) = b - a;
        if dx == 0 {
            let step = dy.signum();
            let edge = if step > 0 { 256 } else { 0 };
            while y != last_y {
                self.integrate(x, y, edge - fy, 2 * fx);
                fy = 256 - edge;
                y += step;
            }
        } else {
            let mut cross = dx * fy - dy * fx;
            let dx_r = if x != last_x { 0xffff_ffff / dx } else { 0 };
            let dy_r = if y != last_y { 0xffff_ffff / dy } else { 0 };
            let div = |v: i64, r: i64| ((v as u64).wrapping_mul(r as u64) >> 32) as i64;
            while x != last_x || y != last_y {
                let left = cross - 256 * dx;
                let up = left + 256 * dy;
                let right = cross + 256 * dy;
                let (tx, ty, step_x, step_y) = if left > 0 && cross <= 0 {
                    let ty = div(-cross, -dx_r);
                    cross -= 256 * dy;
                    (0, ty, -1, 0)
                } else if up > 0 && left <= 0 {
                    cross = left;
                    (div(-cross, dy_r), 256, 0, 1)
                } else if right >= 0 && up <= 0 {
                    cross = right;
                    (256, div(cross, dx_r), 1, 0)
                } else {
                    let tx = div(cross, -dy_r);
                    cross += 256 * dx;
                    (tx, 0, 0, -1)
                };
                self.integrate(x, y, ty - fy, fx + tx);
                (x, y) = (x + step_x, y + step_y);
                (fx, fy) = (tx - step_x * 256, ty - step_y * 256);
            }
        }
        self.integrate(x, y, (b.1 & 255) - fy, fx + (b.0 & 255));
    }

    fn cubic(&mut self, curve: [Grid; 4]) {
        let mut pending = vec![curve];
        while let Some([a, b, c, d]) = pending.pop() {
            let high = self.rows.len() as i64 * 256;
            if [a, b, c, d].iter().all(|p| p.1 < 0) || [a, b, c, d].iter().all(|p| p.1 >= high) {
                continue;
            }
            let flat = |a: i64, b: i64, c: i64, d: i64| {
                (2 * d - 3 * c + a).abs() <= 128 && (d - 3 * b + 2 * a).abs() <= 128
            };
            if flat(a.0, b.0, c.0, d.0) && flat(a.1, b.1, c.1, d.1) {
                self.line(a, d);
            } else {
                let [left, right] = split([a, b, c, d]);
                pending.extend([right, left]);
            }
        }
    }

    fn pixels(self) -> Vec<u8> {
        let coverage = |area: i32| {
            let n = area >> 9;
            (if n < 0 { !n } else { n }).min(255) as u8
        };
        let mut pixels = vec![0; self.width * self.rows.len()];
        for (row, cells) in pixels.chunks_exact_mut(self.width).rev().zip(self.rows) {
            let mut first = 0;
            let mut cover = 0i32;
            for (x, cell) in cells {
                if x >= 0 {
                    row[first..x as usize].fill(coverage(cover));
                }
                cover = cover.wrapping_add(cell.cover.wrapping_mul(512));
                if x >= 0 {
                    row[x as usize] = coverage(cover.wrapping_sub(cell.area));
                }
                first = (x + 1) as usize;
            }
            row[first..].fill(coverage(cover));
        }
        pixels
    }
}

pub(super) fn bitmap(outline: StrokeOutline, width: usize, height: usize) -> Result<Vec<u8>> {
    if outline
        .points
        .iter()
        .any(|p| p.x.unsigned_abs() > 0x1000000 || p.y.unsigned_abs() > 0x1000000)
    {
        return Err("cannot rasterize round stroke");
    }
    let mut raster = Raster {
        rows: Vec::new(),
        width,
    };
    raster.rows.resize_with(height, BTreeMap::new);
    let point = |i: usize| {
        let p = outline.points[i];
        Grid(i64::from(p.x) * 4, i64::from(p.y) * 4)
    };
    let mut first = 0;
    for end in outline.ends {
        let end = usize::from(end);
        let start = point(first);
        let mut from = start;
        let mut i = first + 1;
        while i <= end {
            let to = if outline.tags[i] == 1 {
                let to = point(i);
                raster.line(from, to);
                i += 1;
                to
            } else {
                if i == end || outline.tags[i + 1] != 2 {
                    return Err("invalid cubic stroke contour");
                }
                let to = if i + 2 > end { start } else { point(i + 2) };
                raster.cubic([from, point(i), point(i + 1), to]);
                i += 3;
                to
            };
            from = to;
        }
        raster.line(from, start);
        first = end + 1;
    }
    Ok(raster.pixels())
}
