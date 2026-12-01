//! Disjoint feathered paint strips and the local rectangle clocks for each.
use crate::timeline::Rate;

pub(crate) fn count(width: f64, softness: f64) -> usize {
    if softness == 0. {
        1
    } else {
        (width + 0.5).floor().clamp(1., 64.) as usize
    }
}

pub(crate) fn cells(width: f64, softness: f64) -> impl Iterator<Item = (f64, f64, f64)> {
    let half = width / 2.;
    let softness = softness.min(half);
    let n = count(width, softness);
    let step = width / n as f64;
    (0..n).map(move |i| {
        let weight = if softness == 0. {
            1.
        } else {
            let distance = ((i as f64 + 0.5) * step - half).abs();
            Rate::Smooth.at(((half - distance) / softness).clamp(0., 1.))
        };
        let right = if softness == 0. {
            half
        } else {
            (i + 1) as f64 * step - half
        };
        (i as f64 * step - half, right, weight)
    })
}

pub(crate) fn rectangle(x: f64, per_px: f64, interval: [f64; 2], rows: [f64; 2]) -> [f64; 4] {
    [
        x + interval[0] * per_px,
        rows[0],
        x + interval[1] * per_px,
        rows[1],
    ]
}
