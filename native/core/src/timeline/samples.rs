//! Absolute video ticks and explicit boundaries for sampled host callbacks.
pub(crate) const LIMIT: usize = 250_000;

pub(crate) fn grid(start: f64, end: f64, fps: f64, breaks: &[f64]) -> Option<Vec<f64>> {
    if !(0. <= start && start <= end && end <= 1e7 && (1. ..=240.).contains(&fps)) {
        return None;
    }
    let first = (start * fps).ceil() as u64;
    let stop = (end * fps).ceil() as u64;
    if stop - first > LIMIT as u64 {
        return None;
    }
    let mut times = vec![start];
    times.extend(
        (first..stop)
            .map(|i| i as f64 / fps)
            .filter(|&v| start < v && v < end),
    );
    times.push(end);
    for &t in breaks {
        if !t.is_finite() {
            return None;
        }
        if start < t && t < end {
            times.push(t);
        }
    }
    times.sort_unstable_by(f64::total_cmp);
    times.dedup();
    (times.len() <= LIMIT + 2).then_some(times)
}

