//! Author-time RGB samples used to localize a lyric brush to glyph ink.
use super::Stop;

fn rgb(c: u32) -> [u8; 3] {
    [(c >> 16) as u8, (c >> 8) as u8, c as u8]
}
fn packed([r, g, b]: [u8; 3]) -> u32 {
    u32::from_be_bytes([0, r, g, b])
}
pub(crate) fn mix_rgb(a: u32, b: u32, progress: f64) -> u32 {
    packed(mix(rgb(a), rgb(b), progress))
}
fn mix(a: [u8; 3], b: [u8; 3], progress: f64) -> [u8; 3] {
    let p = if progress.is_nan() {
        1.
    } else {
        progress.clamp(0., 1.)
    };
    std::array::from_fn(|i| {
        let start = f64::from(a[i]);
        (start + (f64::from(b[i]) - start) * p).round_ties_even() as u8
    })
}

fn sample(stops: &[Stop], position: f64) -> [u8; 3] {
    let i = stops.partition_point(|s| s.0 < position);
    if i == 0 || i == stops.len() {
        return stops[i.saturating_sub(1)].1;
    }
    let (a, left) = stops[i - 1];
    let (b, right) = stops[i];
    mix(left, right, (position - a) / (b - a))
}

pub(crate) fn restrict(stops: &[Stop], [left, right]: [f64; 2]) -> Vec<Stop> {
    std::iter::once((left, sample(stops, left)))
        .chain(stops.iter().copied().filter(|s| left < s.0 && s.0 < right))
        .chain([(right, sample(stops, right))])
        .collect()
}

