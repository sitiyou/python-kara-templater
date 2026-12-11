//! Bounded de Casteljau flattening and spatial indexing of vector contours.
mod boolean;
mod edit;
pub(crate) mod guide;
pub(crate) mod icon;
pub(crate) use edit::encode;
pub(crate) mod morph;
mod polyline;
mod raster;
mod stroke;
use super::{hook_index::Reader, records::CAPACITY};
use std::{collections::HashMap, slice};

type Result<T> = std::result::Result<T, &'static str>;
#[derive(Clone, Copy, PartialEq, serde::Deserialize)]
struct Point(f64, f64);
impl Point {
    fn read(r: &mut Reader) -> Result<Self> {
        let read = |r: &mut Reader| -> Result<f64> {
            let v = f64::from_le_bytes(r.take(8)?.try_into().unwrap());
            v.is_finite()
                .then_some(v)
                .ok_or("nonfinite path coordinate")
        };
        Ok(Self(read(r)?, read(r)?))
    }
    fn half(self, other: Self) -> Self {
        Self(
            self.0 + (other.0 - self.0) * 0.5,
            self.1 + (other.1 - self.1) * 0.5,
        )
    }
    fn distance_to_chord(self, a: Self, b: Self) -> f64 {
        let (dx, dy) = (b.0 - a.0, b.1 - a.1);
        let (px, py) = (self.0 - a.0, self.1 - a.1);
        let length = dx * dx + dy * dy;
        if length == 0. {
            return px.hypot(py);
        }
        let t = ((px * dx + py * dy) / length).clamp(0., 1.);
        (px - t * dx).hypot(py - t * dy)
    }
}

#[derive(Clone)]
enum Segment {
    Line(Point),
    Cubic([Point; 3]),
}
#[derive(serde::Deserialize)]
#[serde(untagged)]
enum Coordinates {
    Line(Point),
    Cubic([f64; 6]),
}

impl<'de> serde::Deserialize<'de> for Segment {
    fn deserialize<D: serde::Deserializer<'de>>(d: D) -> std::result::Result<Self, D::Error> {
        Ok(match Coordinates::deserialize(d)? {
            Coordinates::Line(p) => Self::Line(p),
            Coordinates::Cubic([x, y, u, v, a, b]) => {
                Self::Cubic([Point(x, y), Point(u, v), Point(a, b)])
            }
        })
    }
}

fn closed() -> bool {
    true
}

#[derive(Clone, serde::Deserialize)]
pub(super) struct Contour {
    start: Point,
    #[serde(deserialize_with = "nonempty_segments")]
    segments: Vec<Segment>,
    #[serde(default = "closed")]
    closed: bool,
}

fn nonempty_segments<'de, D: serde::Deserializer<'de>>(
    d: D,
) -> std::result::Result<Vec<Segment>, D::Error> {
    let segments = <Vec<Segment> as serde::Deserialize>::deserialize(d)?;
    if segments.is_empty() {
        return Err(serde::de::Error::custom("empty path contour"));
    }
    Ok(segments)
}

pub(crate) fn read_path(input: &[u8]) -> Result<Vec<Contour>> {
    let mut r = Reader(input);
    let mut contours = Vec::new();
    while !r.0.is_empty() {
        let closed = r.u32()? != 0;
        let count = r.u32()?;
        if count == 0 {
            return Err("empty path contour");
        }
        let start = Point::read(&mut r)?;
        let mut segments = Vec::new();
        for _ in 0..count {
            segments.push(match r.take(1)? {
                [1] => Segment::Line(Point::read(&mut r)?),
                [3] => Segment::Cubic([
                    Point::read(&mut r)?,
                    Point::read(&mut r)?,
                    Point::read(&mut r)?,
                ]),
                _ => return Err("invalid path segment"),
            });
        }
        contours.push(Contour {
            start,
            segments,
            closed,
        });
    }
    if contours.is_empty() {
        return Err("empty vector path");
    }
    Ok(contours)
}

struct Flatten {
    points: Vec<Point>,
    tolerance: f64,
    limit: usize,
}
impl Flatten {
    fn emit(&mut self, p: Point) -> Result<()> {
        if self.points.last() != Some(&p) {
            if self.points.len() >= self.limit {
                return Err("curve subdivision point budget exceeded");
            }
            self.points.push(p);
        }
        Ok(())
    }
    fn cubic(&mut self, a: Point, b: Point, c: Point, d: Point, depth: u32) -> Result<()> {
        if b.distance_to_chord(a, d).max(c.distance_to_chord(a, d)) <= self.tolerance {
            return self.emit(d);
        }
        if depth >= 32 {
            return Err("curve subdivision recursion budget exceeded");
        }
        let (ab, bc, cd) = (a.half(b), b.half(c), c.half(d));
        let (abc, bcd) = (ab.half(bc), bc.half(cd));
        let middle = abc.half(bcd);
        self.cubic(a, ab, abc, middle, depth + 1)?;
        self.cubic(middle, bcd, cd, d, depth + 1)
    }
    fn contour(c: &Contour, tolerance: f64, limit: usize, force_close: bool) -> Result<Vec<Point>> {
        let mut f = Self {
            points: vec![c.start],
            tolerance,
            limit,
        };
        let mut prev = c.start;
        for segment in &c.segments {
            match *segment {
                Segment::Line(p) => {
                    f.emit(p)?;
                    prev = p;
                }
                Segment::Cubic([b, c, d]) => {
                    f.cubic(prev, b, c, d, 0)?;
                    prev = d;
                }
            }
        }
        if c.closed || force_close {
            f.emit(c.start)?;
        }
        Ok(f.points)
    }
}

fn controls(path: &[Contour], mut include: impl FnMut(Point)) {
    for contour in path {
        include(contour.start);
        for segment in &contour.segments {
            match *segment {
                Segment::Line(p) => include(p),
                Segment::Cubic(points) => points.into_iter().for_each(&mut include),
            }
        }
    }
}

pub(crate) fn bounds(path: &[Contour]) -> [f64; 4] {
    let mut l = f64::INFINITY;
    let mut t = f64::INFINITY;
    let mut r = f64::NEG_INFINITY;
    let mut b = f64::NEG_INFINITY;
    let mut include = |p: Point| {
        l = l.min(p.0);
        r = r.max(p.0);
        t = t.min(p.1);
        b = b.max(p.1);
    };
    controls(path, &mut include);
    [l, t, r - l, b - t]
}

pub(crate) fn raster_fill(
    path: &[Contour],
    left: f64,
    top: f64,
    width: usize,
    height: usize,
    budget: usize,
) -> Result<Vec<u8>> {
    raster::raster(path, left, top, width, height, budget, true)
}

#[derive(Clone, serde::Deserialize)]
#[serde(try_from = "Vec<Contour>")]
pub(crate) struct ParticleShape(pub(crate) std::rc::Rc<[u8]>);

impl ParticleShape {
    pub(crate) const SIZE: usize = 24;
}

impl TryFrom<Vec<Contour>> for ParticleShape {
    type Error = &'static str;

    fn try_from(mut path: Vec<Contour>) -> Result<Self> {
        if path.is_empty() || path.iter().any(|contour| !contour.closed) {
            return Err("particle shape requires nonempty closed contours");
        }
        let mut finite = true;
        controls(&path, |p| finite &= p.0.is_finite() && p.1.is_finite());
        let [left, top, width, height] = bounds(&path);
        let extent = width.max(height);
        if !finite || !extent.is_finite() || width <= 0. || height <= 0. {
            return Err("particle shape requires finite coordinates and positive bounds");
        }

        // Leave a transparent texel around the silhouette for bilinear sampling.
        let size = Self::SIZE;
        let span = (size - 2) as f64;
        let x = (size as f64 - width / extent * span) / 2.;
        let y = (size as f64 - height / extent * span) / 2.;
        for contour in &mut path {
            contour.map_points(|p| {
                *p = Point((p.0 - left) / extent * span + x, (p.1 - top) / extent * span + y);
            });
        }
        let pixels = raster::raster(&path, 0., 0., size, size, size * size, false)?;
        let pixels = &pixels[1..];
        if !pixels.iter().any(|&coverage| coverage > 0) {
            return Err("particle shape has no filled area at mask resolution");
        }
        Ok(Self(pixels.into()))
    }
}

pub(super) fn grid(path: &[Contour], pad: f64, force_close: bool) -> Result<Vec<f64>> {
    Ok(stroke_grid(path, pad, GridMode::Stroke { force_close })?.0)
}

pub(crate) fn writing_grid(path: &[Contour], pad: f64) -> Result<(Vec<f64>, f64)> {
    stroke_grid(path, pad, GridMode::Writing)
}

pub(crate) fn contour_highlight_grid(path: &[Contour], pad: f64) -> Result<(Vec<f64>, f64)> {
    stroke_grid(path, pad, GridMode::Highlight)
}

#[derive(PartialEq)]
enum GridMode {
    Stroke { force_close: bool },
    Writing,
    Highlight,
}

fn stroke_grid(path: &[Contour], pad: f64, mode: GridMode) -> Result<(Vec<f64>, f64)> {
    let force_close = matches!(mode, GridMode::Stroke { force_close: true });
    let distances = !matches!(mode, GridMode::Stroke { .. });
    let [l, t, w, h] = bounds(path);
    let (x, y) = ((l - pad).floor(), (t - pad).floor());
    let (w, h) = ((l + w + pad).ceil() - x, (t + h + pad).ceil() - y);
    if ![x, y, w, h].iter().all(|v| v.is_finite()) {
        return Err("nonfinite stroke grid");
    }
    let cols = (w / 16.).ceil() as usize;
    let rows = (h / 16.).ceil() as usize;
    let count = cols
        .checked_mul(rows)
        .filter(|&n| n <= (CAPACITY - 4) / 2)
        .ok_or("stroke grid exceeds data texture capacity")?;
    let mut data = vec![0.; 4 + count];
    data[..4].copy_from_slice(&[x, y, cols as f64, rows as f64]);
    let mut buckets = HashMap::<usize, Vec<usize>>::new();
    let mut words = 4 + 2 * count;
    let mut length = 0.;
    for contour in path {
        for line in Flatten::contour(contour, 0.125, 4096, force_close)?.windows(2) {
            let (a, b) = (line[0], line[1]);
            let i = data.len();
            let (dx, dy) = (b.0 - a.0, b.1 - a.1);
            data.extend([a.0, a.1, dx, dy]);
            if distances {
                let step = dx.hypot(dy);
                data.extend([length, step]);
                length += step;
            }
            words += 4 + 2 * usize::from(distances);
            if words > CAPACITY {
                return Err("stroke grid exceeds data texture capacity");
            }
            if mode == GridMode::Highlight {
                continue;
            }
            let range = |a: f64, b: f64, start: f64, n: usize| {
                let low = ((a.min(b) - pad - start) / 16.).floor();
                let high = ((a.max(b) + pad - start) / 16.).floor() + 1.;
                (low as usize).min(n)..(high as usize).min(n)
            };
            let rx = range(a.0, b.0, x, cols);
            let ry = range(a.1, b.1, y, rows);
            words += rx.len() * ry.len();
            if words > CAPACITY {
                return Err("stroke grid exceeds data texture capacity");
            }
            for row in ry {
                for col in rx.clone() {
                    buckets.entry(row * cols + col).or_default().push(i);
                }
            }
        }
    }
    let mut out = vec![x, y, w, h];
    if mode == GridMode::Highlight {
        index_ink_tiles(&mut data, count, cols, [x, y])?;
    } else {
        for i in 0..count {
            data[4 + i] = data.len() as f64;
            let bucket = buckets.get(&i).map_or(&[][..], Vec::as_slice);
            data.push(bucket.len() as f64);
            data.extend(bucket.iter().map(|&v| v as f64));
        }
    }
    out.extend(data);
    Ok((out, length))
}

fn index_ink_tiles(data: &mut Vec<f64>, tiles: usize, cols: usize, [x, y]: [f64; 2]) -> Result<()> {
    let first = 4 + tiles;
    let end = data.len();
    let segments = (end - first) / 6;
    if tiles.checked_mul(segments).is_none_or(|work| work > CAPACITY) {
        return Err("glyph contour tile budget exceeded");
    }
    let mut distances = vec![0.; segments];
    for tile in 0..tiles {
        let center = [x + 16. * ((tile % cols) as f64 + 0.5), y + 16. * ((tile / cols) as f64 + 0.5)];
        let mut nearest = f64::INFINITY;
        for (distance, seg) in distances.iter_mut().zip(data[first..end].chunks_exact(6)) {
            let [dx, dy] = [center[0] - seg[0], center[1] - seg[1]];
            let t = ((dx * seg[2] + dy * seg[3]) / (seg[5] * seg[5])).clamp(0., 1.);
            *distance = (dx - t * seg[2]).powi(2) + (dy - t * seg[3]).powi(2);
            nearest = nearest.min(*distance);
        }
        // Distances vary by at most one tile radius between the center and any
        // pixel, so segments farther than two radii beyond the nearest can be dropped.
        let limit = (nearest.sqrt() + 16. * std::f64::consts::SQRT_2).powi(2);
        let bucket = data.len();
        data[4 + tile] = bucket as f64;
        data.push(0.);
        for (i, _) in distances.iter().enumerate().filter(|&(_, &d)| d <= limit) {
            if data.len() >= CAPACITY {
                return Err("stroke grid exceeds data texture capacity");
            }
            data.push((first + 6 * i) as f64);
        }
        data[bucket] = (data.len() - bucket - 1) as f64;
    }
    Ok(())
}

fn compute(input: &[u8], op: u32, arg: f64, limit: u32) -> Result<Vec<f64>> {
    let path = read_path(input)?;
    match op {
        0 => Ok(bounds(&path).to_vec()),
        1 if path.len() == 1 && arg.is_finite() && arg > 0. && limit >= 2 => {
            Ok(Flatten::contour(&path[0], arg, limit as usize, false)?
                .into_iter()
                .flat_map(|p| [p.0, p.1])
                .collect())
        }
        2 if arg.is_finite() && arg >= 0. => grid(&path, arg, false),
        _ => Err("invalid vector path operation"),
    }
}

/// # Safety
/// Input spans len bytes. Free the returned status-prefixed f64 array or error
/// with kara_free_bytes, using the length written to out.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kara_path(
    ptr: *const u8,
    len: usize,
    out: *mut usize,
    op: u32,
    arg: f64,
    limit: u32,
) -> *mut u8 {
    numbers(
        compute(unsafe { slice::from_raw_parts(ptr, len) }, op, arg, limit),
        unsafe { &mut *out },
    )
}

fn numbers(result: Result<Vec<f64>>, out: &mut usize) -> *mut u8 {
    let mut bytes = Vec::new();
    match result {
        Ok(values) => {
            bytes.reserve(1 + values.len() * 8);
            bytes.push(0);
            for v in values {
                bytes.extend(v.to_le_bytes());
            }
        }
        Err(e) => {
            bytes.push(1);
            bytes.extend(e.as_bytes());
        }
    }
    *out = bytes.len();
    Box::into_raw(bytes.into_boxed_slice()) as *mut u8
}

// Keep font contours in the native path representation across rasterization.
impl Contour {
    pub(crate) fn placed(mut self, [a, b, c, d, x, y]: [f64; 6]) -> Self {
        self.map_points(|p| *p = Point(a * p.0 + c * p.1 + x, b * p.0 + d * p.1 + y));
        self
    }

    fn map_points(&mut self, map: impl Fn(&mut Point)) {
        map(&mut self.start);
        for segment in &mut self.segments {
            match segment {
                Segment::Line(p) => map(p),
                Segment::Cubic(points) => points.iter_mut().for_each(&map),
            }
        }
    }

    pub(super) fn rectangle([width, height]: [f64; 2], rounded: bool) -> Result<Self> {
        if width <= 0. || height <= 0. {
            return Err("rectangle dimensions must be positive");
        }
        let points = if rounded {
            let radius = (width.min(height) * 0.22).max(1.);
            let rx = (width / 2.).min(radius);
            let ry = (height / 2.).min(radius);
            let mut points = Vec::with_capacity(20);
            for (i, [x, y]) in [
                [width - rx, ry],
                [width - rx, height - ry],
                [rx, height - ry],
                [rx, ry],
            ]
            .into_iter()
            .enumerate()
            {
                for step in 0..5 {
                    let angle = (i as f64 - 1. + step as f64 / 4.) * std::f64::consts::PI / 2.;
                    points.push(Point(x + rx * angle.cos(), y + ry * angle.sin()));
                }
            }
            points
        } else {
            vec![
                Point(0., 0.),
                Point(width, 0.),
                Point(width, height),
                Point(0., height),
            ]
        };
        Ok(Self {
            start: points[0],
            segments: points.into_iter().skip(1).map(Segment::Line).collect(),
            closed: true,
        })
    }

    pub(super) fn from_glyph(
        start: [f64; 2],
        segments: Vec<Vec<f64>>,
        offset: [f64; 2],
    ) -> Result<Self> {
        let point = |x: f64, y: f64| Point(x + offset[0], y + offset[1]);
        let segments = segments
            .into_iter()
            .map(|v| match v[..] {
                [x, y] => Ok(Segment::Line(point(x, y))),
                [x1, y1, x2, y2, x, y] => {
                    Ok(Segment::Cubic([point(x1, y1), point(x2, y2), point(x, y)]))
                }
                _ => Err("invalid glyph contour"),
            })
            .collect::<Result<_>>()?;
        Ok(Self {
            start: point(start[0], start[1]),
            segments,
            closed: true,
        })
    }
}

#[derive(Default)]
pub(super) struct Paint {
    pub border: f64,
    pub blur: f64,
    pub flags: u32,
    pub sweep: [f64; 2],
}

pub(super) fn paint(
    path: &[Contour],
    paint: &Paint,
    budget: usize,
) -> Result<Vec<super::masks::Mask>> {
    if !(0. ..=100.).contains(&paint.blur) {
        return Err("Blur radius must be in 0..100 ASS pixels");
    }
    if !(0. ..=32767.).contains(&paint.border) {
        return Err("invalid stroke radius");
    }
    if !paint.sweep.iter().all(|v| v.is_finite()) {
        return Err("invalid sweep offset");
    }
    if path.is_empty() {
        return Ok(Vec::new());
    }
    let [x, y, w, h] = bounds(path);
    let sigma = paint.blur * 2. / 256f64.ln().sqrt();
    let padding = (paint.border + 4. * sigma).ceil() + 2.;
    let left = x.floor() - padding;
    let top = y.floor() - padding;
    let [dx, dy] = paint.sweep;
    let width = (x + w).ceil() + padding - left + dx.abs().ceil();
    let height = (y + h).ceil() + padding - top + dy.abs().ceil();
    let left = left + dx.floor().min(0.);
    let top = top + dy.floor().min(0.);
    if width * height > budget as f64 || !width.is_finite() || !height.is_finite() {
        return Err("glyph raster pixel budget exceeded");
    }
    if left < i32::MIN as f64
        || left + width > i32::MAX as f64
        || top < i32::MIN as f64
        || top + height > i32::MAX as f64
    {
        return Err("invalid glyph raster origin");
    }
    let (width, height) = (width as usize, height as usize);
    let fill = raster_fill(path, left, top, width, height, budget)?;
    let stroke = (paint.border > 0.)
        .then(|| stroke::bitmap(path, left, top, width, height, paint.border))
        .transpose()?;
    let mut masks = super::masks::compose(
        super::masks::Size {
            w: width,
            h: height,
        },
        &fill[1..],
        stroke.as_deref(),
        sigma,
        paint.flags,
        paint.sweep,
    )?;
    for m in &mut masks {
        m.x += left as i32;
        m.y += top as i32;
    }
    Ok(masks)
}

/// # Safety
/// Input spans len encoded contour bytes. Free the owned status-prefixed planes with kara_free_bytes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kara_path_paint(
    ptr: *const u8,
    len: usize,
    out: *mut usize,
    border: f64,
    blur: f64,
    flags: u32,
    dx: f64,
    dy: f64,
    budget: u32,
) -> *mut u8 {
    let data = read_path(unsafe { slice::from_raw_parts(ptr, len) })
        .and_then(|path| {
            paint(
                &path,
                &Paint {
                    border,
                    blur,
                    flags,
                    sweep: [dx, dy],
                },
                budget as usize,
            )
        })
        .map(super::masks::encode)
        .unwrap_or_else(|e| {
            let mut data = vec![1];
            data.extend(e.as_bytes());
            data
        });
    unsafe { *out = data.len() };
    Box::into_raw(data.into_boxed_slice()) as *mut u8
}
