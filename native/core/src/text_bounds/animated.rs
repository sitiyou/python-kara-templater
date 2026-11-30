//! Resolve a source range once, then measure its glyphs under sampled transforms.
use crate::affine::Pose;
use std::slice;

/// # Safety
/// Cells contain source start/end, measured left/width/height, pen x and layout
/// scales. Output has room for one [index, local left, width, height] per cell.
#[no_mangle]
pub unsafe extern "C" fn kara_prepare_text_range(
    cells: *const [f64; 8],
    count: usize,
    length: usize,
    start: f64,
    end: f64,
    out: *mut [f64; 4],
) -> isize {
    if !(start >= 0. && start < end && end <= length as f64) {
        return -1;
    }
    if count == 0 {
        return -2;
    }
    let mut selected = 0;
    let mut last = 0.;
    for (index, &[a, b, x, w, h, pen, sx, sy]) in
        slice::from_raw_parts(cells, count).iter().enumerate()
    {
        if a < end && b > start {
            if selected == 0 && a != start {
                return -2;
            }
            if !(sx > 0. && sy > 0.) {
                return -3;
            }
            *out.add(selected) = [index as f64, (x - pen) / sx, w / sx, h / sy];
            selected += 1;
            last = b;
        }
    }
    if selected == 0 || last != end {
        -2
    } else {
        selected as isize
    }
}

/// # Safety
/// The prepared cells and sampled affine matrices each span count records.
/// The output receives the union in script pixels. Zero indicates invalid geometry.
#[no_mangle]
pub unsafe extern "C" fn kara_posed_text_bounds(
    cells: *const [f64; 4],
    matrices: *const [f64; 6],
    count: usize,
    out: &mut [f64; 4],
) -> i32 {
    if count == 0 {
        return 0;
    }
    let mut bounds = super::Bounds::default();
    for (&[_, left, width, height], &m) in slice::from_raw_parts(cells, count)
        .iter()
        .zip(slice::from_raw_parts(matrices, count))
    {
        let pose = Pose::from(m);
        let mut glyph = super::Bounds::default();
        for (x, y) in [
            (left, 0.),
            (left + width, 0.),
            (left + width, height),
            (left, height),
        ] {
            let (x, y) = pose.point(x, y);
            if !x.is_finite() || !y.is_finite() {
                return 0;
            }
            glyph.include([x, y, 0., 0.]);
        }
        bounds.include(glyph.rect().unwrap());
    }
    *out = bounds.rect().unwrap();
    1
}
