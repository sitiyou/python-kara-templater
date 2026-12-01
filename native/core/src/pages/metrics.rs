//! Baseline, body ascent/descent and additional ruby headroom for a measured row.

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

