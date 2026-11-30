//! Round joins on the FreeType 26.6 grid, rendered into the fill's pixel viewport.
use super::{Contour, Point, Result, Segment};
mod round;
mod wide;
use fontdone::{
    grays,
    outline::{Outline, OutlinePoint},
};
use round::{Grid, Round};

#[derive(Default)]
struct StrokeOutline {
    points: Vec<OutlinePoint>,
    tags: Vec<u8>,
    ends: Vec<u16>,
}
impl StrokeOutline {
    fn bitmap(self, width: usize, height: usize) -> Result<Vec<u8>> {
        if self.points.len() > i16::MAX as usize + 1 {
            return wide::bitmap(self, width, height);
        }
        let outline = Outline {
            n_contours: self.ends.len() as i32,
            contours: self.ends.into_iter().map(|end| end as i16).collect(),
            points: self.points,
            tags: self.tags,
            ..Outline::default()
        };
        grays::rasterize_in_box(outline, width, height)
            .map(|s| s.pixels)
            .map_err(|_| "cannot rasterize round stroke")
    }
}

pub(super) fn bitmap(
    path: &[Contour],
    left: f64,
    top: f64,
    width: usize,
    height: usize,
    radius: f64,
) -> Result<Vec<u8>> {
    if !(0. ..=32767.).contains(&radius) || radius == 0. {
        return Err("invalid stroke radius");
    }
    let point = |p: Point| -> Result<Grid> {
        let x = p.0 - left;
        let y = height as f64 - (p.1 - top);
        if x.abs() > 16_777_215. || y.abs() > 16_777_215. {
            return Err("invalid stroke coordinate");
        }
        Ok(Grid((x * 64.).round() as i64, (y * 64.).round() as i64))
    };
    let mut outline = StrokeOutline::default();
    for contour in path {
        let mut stroke = Round::new(point(contour.start)?, (radius * 64.).round() as _);
        for segment in &contour.segments {
            match segment {
                Segment::Line(p) => stroke.line(point(*p)?),
                Segment::Cubic([a, b, c]) => stroke.cubic(point(*a)?, point(*b)?, point(*c)?),
            }
        }
        stroke.finish(&mut outline)?;
    }
    outline.bitmap(width, height)
}

/// # Safety
/// Input spans len encoded contour bytes. Free status-prefixed mask using kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_raster_stroke(
    ptr: *const u8,
    len: usize,
    out: *mut usize,
    left: f64,
    top: f64,
    w: u32,
    h: u32,
    budget: u32,
    radius: f64,
) -> *mut u8 {
    let result = (|| {
        if w == 0
            || h == 0
            || w.checked_mul(h).is_none_or(|n| n > budget)
            || !left.is_finite()
            || !top.is_finite()
        {
            return Err("invalid stroke bitmap dimensions or budget");
        }
        let path = super::read_path(std::slice::from_raw_parts(ptr, len))?;
        bitmap(&path, left, top, w as usize, h as usize, radius)
    })();
    let data = match result {
        Ok(mut data) => {
            data.insert(0, 0);
            data
        }
        Err(e) => {
            let mut data = vec![1];
            data.extend(e.as_bytes());
            data
        }
    };
    *out = data.len();
    Box::into_raw(data.into_boxed_slice()) as *mut u8
}
