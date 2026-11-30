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

/// # Safety
/// breaks spans count aligned f64s. The caller frees the returned f64 bytes
/// with kara_free_bytes using the byte length written to size.
#[no_mangle]
pub unsafe extern "C" fn kara_sample_times(
    start: f64,
    end: f64,
    fps: f64,
    breaks: *const f64,
    count: usize,
    size: *mut usize,
) -> *mut u8 {
    let breaks = if count == 0 {
        &[]
    } else {
        std::slice::from_raw_parts(breaks, count)
    };
    let Some(times) = grid(start, end, fps, breaks) else {
        *size = 0;
        return std::ptr::null_mut();
    };
    let bytes: Vec<_> = times.into_iter().flat_map(f64::to_ne_bytes).collect();
    *size = bytes.len();
    Box::into_raw(bytes.into_boxed_slice()) as *mut u8
}
