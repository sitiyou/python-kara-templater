//! Baseline, body ascent/descent and additional ruby headroom for a measured row.
use std::slice;

pub(crate) fn horizontal(
    [top, height]: [f64; 2],
    bounds: [f64; 2],
    baseline: f64,
    [reserved, secondary]: [f64; 2],
    borders: impl Iterator<Item = f64>,
    readings: impl Iterator<Item = [f64; 2]>,
) -> [f64; 4] {
    let pad = borders.map(|b| b + secondary).fold(reserved, f64::max);
    let body_top = top - pad;
    let highest = readings
        .map(|[y, b]| y - reserved.max(b + secondary))
        .fold(body_top.min(bounds[0]), f64::min);
    let bottom = (top + height + pad).max(bounds[0] + bounds[1]);
    [
        baseline,
        baseline - body_top,
        bottom - baseline,
        body_top - highest,
    ]
}

pub(crate) fn reserve([base, ascent, descent, ruby]: [f64; 4], [y, h]: [f64; 2]) -> [f64; 4] {
    [
        base,
        ascent,
        descent.max(y + h - base),
        ruby.max(base - ascent - y),
    ]
}

/// # Safety
/// The seven header doubles are the body top/height, total top/height, baseline
/// and two stroke widths. The remaining arrays hold one border per body cell
/// and one [top, border] pair per reading cell. The output contains four doubles.
#[no_mangle]
pub unsafe extern "C" fn kara_row_metrics(
    header: &[f64; 7],
    body: *const f64,
    n: usize,
    readings: *const [f64; 2],
    m: usize,
    out: &mut [f64; 4],
) {
    let &[y, h, top, height, baseline, reserved, secondary] = header;
    let body = if n == 0 {
        &[]
    } else {
        slice::from_raw_parts(body, n)
    };
    let readings = if m == 0 {
        &[]
    } else {
        slice::from_raw_parts(readings, m)
    };
    *out = horizontal(
        [y, h],
        [top, height],
        baseline,
        [reserved, secondary],
        body.iter().copied(),
        readings.iter().copied(),
    );
}
