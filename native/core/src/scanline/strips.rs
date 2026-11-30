//! Disjoint feathered paint strips and the local rectangle clocks for each.
use crate::{clips::validate_rectangles, timeline::Rate};
use std::slice;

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

pub(crate) struct StripPlan {
    pub weight: f64,
    pub sung_host: bool,
    pub records: Vec<[f64; 5]>,
}

pub(crate) fn plan_strips(
    path: &[[f64; 3]],
    width: f64,
    softness: f64,
    rows: [f64; 2],
    flags: u32,
) -> Option<Vec<StripPlan>> {
    let [first, last] = [path.first()?[0], path.last()?[0]];
    if !width.is_finite() || width <= 0. || !softness.is_finite() || softness < 0. || flags > 15 {
        return None;
    }
    let sides = flags & 1 != 0;
    let same_coverage = flags & 2 != 0;
    let same_paint = flags & 4 != 0;
    let reverse = flags & 8 != 0;
    let mut runs: Vec<(f64, f64, f64)> = Vec::new();
    for (lo, hi, w) in cells(width, softness) {
        if let Some(prev) = runs.last_mut().filter(|r| r.2 == w) {
            prev.1 = hi;
        } else {
            runs.push((lo, hi, w));
        }
    }
    let mut out = Vec::new();
    let mut emit = |lo: f64, hi: f64, w: f64, _left_paint: bool| -> Option<()> {
        let sung_host = (hi <= 0.) != reverse;
        let mut keys = Vec::with_capacity(path.len() + 2);
        let empty = |t| [t, 0., rows[0], 0., rows[1]];
        keys.push(empty(first));
        for &[t, x, per_px] in path {
            let [l, top, r, bottom] = rectangle(x, per_px, [lo, hi], rows);
            keys.push([t, l, top, r, bottom]);
        }
        keys.push(empty(last));
        if validate_rectangles(&keys) != 0 {
            return None;
        }
        out.push(StripPlan {
            weight: w,
            sung_host,
            records: keys,
        });
        Some(())
    };
    for (lo, hi, w) in runs {
        if lo >= 0. || (same_paint && (!sides || (w == 1. && same_coverage))) {
            emit(lo, hi, w, false)?;
        } else if hi <= 0. {
            emit(lo, hi, w, true)?;
        } else {
            emit(lo, 0., w, true)?;
            emit(0., hi, w, false)?;
        }
    }
    Some(out)
}

fn build(
    path: &[[f64; 3]],
    width: f64,
    softness: f64,
    rows: [f64; 2],
    flags: u32,
) -> Option<Vec<f64>> {
    let [first, last] = [path.first()?[0], path.last()?[0]];
    if !width.is_finite() || width <= 0. || !softness.is_finite() || softness < 0. || flags > 15 {
        return None;
    }
    let sides = flags & 1 != 0;
    let same_coverage = flags & 2 != 0;
    let same_paint = flags & 4 != 0;
    let reverse = flags & 8 != 0;
    let mut runs: Vec<(f64, f64, f64)> = Vec::new();
    for (lo, hi, w) in cells(width, softness) {
        if let Some(prev) = runs.last_mut().filter(|r| r.2 == w) {
            prev.1 = hi;
        } else {
            runs.push((lo, hi, w));
        }
    }
    let mut out = Vec::new();
    let mut emit = |lo: f64, hi: f64, w: f64, left_paint: bool| -> Option<()> {
        // An unsplit opaque core may cross the front. Its host is the
        // right-hand drawing even when the two brush values coincide.
        let sung_paint = left_paint != reverse;
        let sung_host = (hi <= 0.) != reverse;
        out.extend([
            lo,
            hi,
            w,
            u8::from(sung_paint) as f64,
            u8::from(sung_host) as f64,
        ]);
        let mut keys = Vec::with_capacity(path.len() + 2);
        let empty = |t| [t, 0., rows[0], 0., rows[1]];
        keys.push(empty(first));
        for &[t, x, per_px] in path {
            let [l, top, r, bottom] = rectangle(x, per_px, [lo, hi], rows);
            keys.push([t, l, top, r, bottom]);
        }
        keys.push(empty(last));
        if validate_rectangles(&keys) != 0 {
            return None;
        }
        out.extend(keys.into_iter().flatten());
        Some(())
    };
    for (lo, hi, w) in runs {
        if lo >= 0. || (same_paint && (!sides || (w == 1. && same_coverage))) {
            emit(lo, hi, w, false)?;
        } else if hi <= 0. {
            emit(lo, hi, w, true)?;
        } else {
            emit(lo, 0., w, true)?;
            emit(0., hi, w, false)?;
        }
    }
    Some(out)
}

/// # Safety
/// ptr spans n aligned [time, center, local units per pixel] records. Free the
/// returned little-endian double records using kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_scanline_strips(
    ptr: *const [f64; 3],
    n: usize,
    width: f64,
    softness: f64,
    top: f64,
    bottom: f64,
    flags: u32,
    size: *mut usize,
) -> *mut u8 {
    let result = if n == 0 {
        None
    } else {
        build(
            slice::from_raw_parts(ptr, n),
            width,
            softness,
            [top, bottom],
            flags,
        )
    };
    super::encoded(
        result.ok_or("invalid scanline strip geometry or clocks"),
        &mut *size,
    )
}
