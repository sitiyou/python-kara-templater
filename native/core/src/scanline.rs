//! Project scanline motion into the glyph's local space while preserving its
//! visible width during note attacks and releases.
pub(crate) mod paint;
pub(crate) mod row;
pub(crate) mod strips;
use super::timeline::seconds;

type Result<T> = std::result::Result<T, &'static str>;

struct Pulse {
    start: f64,
    duration: f64,
    peak_time: f64,
    shape: Shape,
}

enum Shape {
    Linear { peak_at: f64, peak: f64 },
    Zoom { note: f64, exponent: f64 },
}

impl Pulse {
    fn read([kind, start, duration, peak_time, a, b]: [f64; 6]) -> Result<Self> {
        let shape = match kind {
            0. if a > 0. && a < 1. && b > 0. => Shape::Linear {
                peak_at: a,
                peak: b,
            },
            1. if a > 0. && b >= 1. => Shape::Zoom {
                note: a,
                exponent: b,
            },
            _ => return Err("invalid scanline pulse"),
        };
        if duration < 0. || peak_time < 0. || peak_time > duration {
            return Err("invalid scanline duration");
        }
        Ok(Self {
            start,
            duration,
            peak_time,
            shape,
        })
    }

    fn inverse(&self, elapsed: f64) -> f64 {
        let p = if self.duration > 0. {
            (elapsed / self.duration).clamp(0., 1.)
        } else {
            0.
        };
        let scale = match self.shape {
            Shape::Linear { peak_at, peak } => {
                let weight = if p <= peak_at {
                    p / peak_at
                } else {
                    (1. - p) / (1. - peak_at)
                };
                1. + (peak - 1.) * weight
            }
            Shape::Zoom { note, exponent } => {
                let time = p * self.duration;
                let distance = if time <= note {
                    1. - (time / note).min(1.)
                } else {
                    ((time - note) / 0.30).min(1.)
                };
                1. + 0.10 * (1. - distance.powf(exponent))
            }
        };
        1. / scale
    }

    fn refine(&self, a: f64, b: f64, width: f64, add: &mut impl FnMut(f64)) {
        let mid = (a + b) / 2.;
        if b - a <= 0.01 || mid <= a || mid >= b {
            return;
        }
        let error = (self.inverse(mid) - (self.inverse(a) + self.inverse(b)) / 2.).abs();
        if error * width / 2. > 0.25 {
            self.refine(a, mid, width, add);
            add(mid);
            self.refine(mid, b, width, add);
        }
    }
}

pub(crate) fn band(input: &[f64], count: usize) -> Result<Vec<[f64; 3]>> {
    let &[scale, origin, width, ref rest @ ..] = input else {
        return Err("missing band geometry");
    };
    if scale == 0. || width < 0. || count < 2 || !input.iter().all(|x| x.is_finite()) {
        return Err("invalid band geometry");
    }
    let (path, pulses) = rest
        .split_at_checked(count.checked_mul(2).ok_or("invalid path length")?)
        .ok_or("invalid path length")?;
    let (path, _) = split_records::<2>(path, count)?;
    let pulses = pulse_list(pulses)?;
    mapped_band(path, scale, origin, width, &pulses)
}

fn pulse_list(pulses: &[f64]) -> Result<Vec<Pulse>> {
    let parts = pulses.chunks_exact(6);
    if !parts.remainder().is_empty() || pulses.iter().any(|v| !v.is_finite()) {
        return Err("invalid scanline pulses");
    }
    parts.map(|p| Pulse::read(p.try_into().unwrap())).collect()
}

fn mapped_band(
    path: &[[f64; 2]],
    scale: f64,
    origin: f64,
    width: f64,
    pulses: &[Pulse],
) -> Result<Vec<[f64; 3]>> {
    let count = path.len();
    if count < 2
        || path.iter().flatten().any(|v| !v.is_finite())
        || path.windows(2).any(|w| w[0][0] > w[1][0])
    {
        return Err("invalid scanline path");
    }
    if pulses.is_empty() {
        return Ok(path.iter().map(|&[t, x]| [t, x, 1. / scale]).collect());
    }
    let first = path[0][0];
    let stop = path[count - 1][0];
    let mut times: Vec<_> = path.iter().map(|p| p[0]).collect();
    for pulse in pulses {
        let mut add = |dt| {
            let t = seconds((pulse.start + dt) - origin);
            if t > first && t < stop {
                times.push(t);
            }
        };
        add(0.);
        pulse.refine(0., pulse.peak_time, width, &mut add);
        add(pulse.peak_time);
        pulse.refine(pulse.peak_time, pulse.duration, width, &mut add);
        add(pulse.duration);
    }
    times.sort_unstable_by(f64::total_cmp);
    times.dedup();
    let mut keys = Vec::new();
    let mut segment = 0;
    for t in times {
        while t > path[segment + 1][0] {
            segment += 1;
        }
        let [a, left] = path[segment];
        let [b, right] = path[segment + 1];
        let x = if t == a {
            left
        } else {
            left + (right - left) * ((t - a) / (b - a))
        };
        let mut inverse = 1.;
        let mut before = None;
        for pulse in pulses {
            let end = seconds(pulse.start + pulse.duration - origin);
            if t == end && t > first {
                before = Some(pulse.inverse(pulse.duration));
            }
            let elapsed = seconds((t + origin) - pulse.start);
            if elapsed >= 0. && t < end {
                inverse = pulse.inverse(elapsed);
                break;
            }
        }
        if let Some(value) = before.filter(|v| *v != inverse) {
            keys.push([t, x, value / scale]);
            if t == stop {
                continue;
            }
        }
        keys.push([t, x, inverse / scale]);
    }
    Ok(keys)
}

/// Split a glyph's moving position and inverse scale on its local paint clock.
pub(crate) fn paint_tracks(keys: &[[f64; 3]], origin: f64) -> [Vec<[f64; 2]>; 2] {
    [1, 2].map(|i| keys.iter().map(|p| [p[0] - origin, p[i]]).collect())
}

/// # Safety
/// ptr spans len aligned f64 values. Free the returned little-endian
/// (time, position, local units per pixel) records with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_scanline_band(
    ptr: *const f64,
    len: usize,
    count: usize,
    size: *mut usize,
) -> *mut u8 {
    encoded(
        band(std::slice::from_raw_parts(ptr, len), count).map(|v| v.into_iter().flatten()),
        &mut *size,
    )
}

fn split_records<const N: usize>(data: &[f64], count: usize) -> Result<(&[[f64; N]], &[f64])> {
    let (head, tail) = data
        .split_at_checked(count.checked_mul(N).ok_or("too many scanline records")?)
        .ok_or("truncated scanline records")?;
    // Arrays have the same alignment and contiguous layout as their elements.
    Ok((
        unsafe { std::slice::from_raw_parts(head.as_ptr().cast(), count) },
        tail,
    ))
}

fn sweeps(data: &[f64], notes: usize, previous: usize, flags: u32) -> Result<Vec<[f64; 4]>> {
    let &[left, width, delay, first, pixel, ref rest @ ..] = data else {
        return Err("missing sweep geometry");
    };
    if !data.iter().all(|v| v.is_finite()) || pixel < 0. || flags > 3 {
        return Err("invalid sweep geometry");
    }
    let (parts, rest) = split_records::<4>(rest, notes)?;
    let (previous, rest) = split_records::<4>(rest, previous)?;
    let (releases, tail) = split_records::<2>(rest, rest.len() / 2)?;
    if !tail.is_empty() {
        return Err("invalid sweep release");
    }
    Ok(SweepAxis {
        left,
        width,
        delay,
        first: (flags & 1 != 0).then_some(first),
        pixel,
        reverse: flags & 2 != 0,
    }
    .sweeps(parts, previous, releases))
}

struct SweepAxis {
    left: f64,
    width: f64,
    delay: f64,
    first: Option<f64>,
    pixel: f64,
    reverse: bool,
}
impl SweepAxis {
    fn sweeps(
        &self,
        parts: &[[f64; 4]],
        previous: &[[f64; 4]],
        releases: &[[f64; 2]],
    ) -> Vec<[f64; 4]> {
        let Self {
            left,
            width,
            delay,
            mut first,
            pixel,
            reverse,
        } = *self;
        let mut out = Vec::new();
        if width == 0. {
            return out;
        }
        let x = |f: f64| {
            if reverse {
                left + width - width * f
            } else {
                left + width * f
            }
        };
        for &[lo, hi, a, b] in parts {
            let mut start = lo + delay;
            let end = hi + delay;
            let mut from = x(a);
            let to = x(b);
            if a == 0. && b == 0. {
                if first == Some(start) {
                    first = Some(end);
                }
                continue;
            }
            let release = || {
                releases
                    .iter()
                    .find(|r| r[0] == end && b == 1.)
                    .map(|r| [end, r[1], to, to])
            };
            if end <= start {
                if a > 0. || b < 1. {
                    out.push([end, end, to, to]);
                    out.extend(release());
                }
                continue;
            }
            let onset = start;
            let duration = end - start;
            let span = to - from;
            let mut arrival = previous
                .iter()
                .rev()
                .find(|p| a == 0. && p[1] <= start + 1e-9)
                .map_or(from, |p| p[3]);
            if first == Some(start) && a == 0. {
                let threshold = (pixel / span.abs()).min(1.);
                let ticks = (100. * duration * threshold).floor() + 1.;
                start = end.min(start + ticks / 100.);
                from += span * (start - onset) / duration;
                arrival = from;
            }
            if arrival != from {
                let join = (start + 0.01).min(end);
                let next = to - span * (end - join) / duration;
                out.push([start, join, arrival, next]);
                start = join;
                from = next;
            }
            if start < end {
                out.push([start, end, from, to]);
            }
            out.extend(release());
        }
        out
    }
}

fn intersect([start, end, from, to]: [f64; 4], left: f64, right: f64) -> Option<[f64; 4]> {
    let width = to - from;
    if width == 0. {
        return (left <= from && from <= right).then_some([start, end, from, to]);
    }
    let (a, b) = ((left - from) / width, (right - from) / width);
    let (lo, hi) = (a.min(b).max(0.), a.max(b).min(1.));
    (lo < hi).then_some([
        start + lo * (end - start),
        start + hi * (end - start),
        from + lo * width,
        from + hi * width,
    ])
}

fn paths(data: &[f64], own: usize, resume: bool) -> Result<Vec<f64>> {
    let &[left, right, origin, glyph_x, scale, start, ref rest @ ..] = data else {
        return Err("missing path geometry");
    };
    if !data.iter().all(|v| v.is_finite()) || scale == 0. {
        return Err("invalid path geometry");
    }
    let (own, neighbors) = split_records::<4>(rest, own)?;
    let (neighbors, tail) = split_records::<4>(neighbors, neighbors.len() / 4)?;
    if !tail.is_empty() {
        return Err("invalid neighboring sweep");
    }
    Ok(encode_paths(front_paths(
        own,
        neighbors.iter().copied(),
        [left, right, origin, glyph_x, scale],
        resume.then_some(start),
    )))
}

fn front_paths(
    own: &[[f64; 4]],
    neighbors: impl Iterator<Item = [f64; 4]>,
    [left, right, origin, glyph_x, scale]: [f64; 5],
    resume: Option<f64>,
) -> Vec<Vec<[f64; 2]>> {
    let mut movements = own.to_vec();
    movements.extend(neighbors.filter_map(|s| intersect(s, left, right)));
    if let Some(start) = resume {
        movements.retain_mut(|s| {
            if s[1] <= start {
                return false;
            }
            if s[0] < start {
                s[2] += (s[3] - s[2]) * ((start - s[0]) / (s[1] - s[0]));
                s[0] = start;
            }
            true
        });
    }
    movements.sort_by(|a, b| a[0].total_cmp(&b[0]));
    let mut last: Option<(f64, f64)> = None;
    let mut out = Vec::new();
    let mut path = Vec::new();
    let point = |t, x| [seconds(t - origin), (x - glyph_x) / scale];
    for [start, stop, from, to] in movements {
        if start == stop {
            continue;
        }
        if last.is_none_or(|(end, x)| (end - start).abs() > 1e-9 || (x - from).abs() > 1e-8) {
            if !path.is_empty() {
                out.push(std::mem::take(&mut path));
            }
            path.push(point(start, from));
        }
        path.push(point(stop, to));
        last = Some((stop, to));
    }
    if !path.is_empty() {
        out.push(path);
    }
    out
}

fn encode_paths(paths: Vec<Vec<[f64; 2]>>) -> Vec<f64> {
    paths
        .into_iter()
        .flat_map(|path| std::iter::once(path.len() as f64).chain(path.into_iter().flatten()))
        .collect()
}

pub(crate) fn encoded(values: Result<impl IntoIterator<Item = f64>>, size: &mut usize) -> *mut u8 {
    let Ok(values) = values else {
        *size = 0;
        return std::ptr::null_mut();
    };
    let bytes: Vec<_> = values.into_iter().flat_map(f64::to_le_bytes).collect();
    *size = bytes.len();
    Box::into_raw(bytes.into_boxed_slice()) as *mut u8
}

/// # Safety
/// ptr spans len aligned f64 values. Free the returned sweep records with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_scanline_sweeps(
    ptr: *const f64,
    len: usize,
    notes: usize,
    previous: usize,
    flags: u32,
    size: *mut usize,
) -> *mut u8 {
    encoded(
        sweeps(std::slice::from_raw_parts(ptr, len), notes, previous, flags)
            .map(|v| v.into_iter().flatten()),
        &mut *size,
    )
}

/// # Safety
/// ptr spans len aligned f64 values. Each output path is an f64 count followed by
/// (local time, local position) pairs. Free its bytes with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_scanline_paths(
    ptr: *const f64,
    len: usize,
    own: usize,
    resume: u32,
    size: *mut usize,
) -> *mut u8 {
    encoded(
        paths(std::slice::from_raw_parts(ptr, len), own, resume != 0),
        &mut *size,
    )
}

fn release_clock(data: &[f64], finish: bool) -> Result<Vec<f64>> {
    let (&complete, rest) = data.split_first().ok_or("missing release clock")?;
    let (notes, tail) = split_records::<2>(rest, rest.len() / 2)?;
    if !tail.is_empty() || !data.iter().all(|x| x.is_finite()) || notes.iter().any(|p| p[1] < p[0])
    {
        return Err("invalid note interval");
    }
    let (first, releases) = releases(notes.to_vec(), finish.then_some(complete));
    Ok(first
        .into_iter()
        .chain(releases.into_iter().flatten())
        .collect())
}

fn releases(mut notes: Vec<[f64; 2]>, complete: Option<f64>) -> (Option<f64>, Vec<[f64; 2]>) {
    notes.sort_by(|a, b| a[0].total_cmp(&b[0]).then(a[1].total_cmp(&b[1])));
    let Some((&[first, mut end], later)) = notes.split_first() else {
        return (None, Vec::new());
    };
    let mut out = Vec::new();
    for &[start, stop] in later {
        if start > end + 1e-9 {
            out.push([end, start.min(end + 0.01)]);
        }
        end = end.max(stop);
    }
    if let Some(complete) = complete.filter(|&t| end < t) {
        out.push([end, complete.min(end + 0.01)]);
    }
    (Some(first), out)
}

/// # Safety
/// ptr spans len aligned f64 values. The result contains the first onset and
/// release pairs in absolute seconds. Release its bytes with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_scanline_clock(
    ptr: *const f64,
    len: usize,
    complete: u32,
    size: *mut usize,
) -> *mut u8 {
    encoded(
        release_clock(std::slice::from_raw_parts(ptr, len), complete != 0),
        &mut *size,
    )
}
