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
            if first == Some(start) && a == 0. {
                let threshold = (pixel / span.abs()).min(1.);
                let ticks = (100. * duration * threshold).floor() + 1.;
                start = end.min(start + ticks / 100.);
                from += span * (start - onset) / duration;
            }
            if start < end {
                out.push([start, end, from, to]);
            }
            out.extend(release());
        }
        out
    }
}

/// Join row-space fronts before glyph clipping or pulse scaling.
fn join_front(passes: &mut Vec<[f64; 4]>, [end, edge]: [f64; 2], restart_edge: Option<f64>, reverse: bool) {
    let Some(&[start, stop, from, to]) = passes.first() else {
        return;
    };
    let direction = if reverse { -1. } else { 1. };
    let edge = if start > end + 1e-9 {
        let Some(clear) = restart_edge else { return };
        let clear = direction * (direction * clear).max(direction * edge);
        if direction * (from - clear) >= 0. {
            return;
        }
        clear
    } else if start < end - 1e-9 {
        return;
    } else {
        edge
    };
    if from == edge {
        return;
    }
    if (from - edge) * direction > 0. {
        // Bridge whitespace in the first centisecond.
        if stop > start {
            let join = (start + 0.01).min(stop);
            let x = from + (to - from) * ((join - start) / (stop - start));
            passes[0] = [start, join, edge, x];
            if join < stop {
                passes.insert(1, [join, stop, x, to]);
            }
        }
        return;
    }

    // Tilted glyph bounds overlap. Hold at the old edge until the incoming
    // path crosses it, even if that takes several reading checkpoints.
    let mut last = from;
    for i in 0..passes.len() {
        let [a, b, x, y] = passes[i];
        if (x - last) * direction < 0. || (x - edge) * direction >= 0. {
            break; // A repeated note starts its own sweep.
        }
        last = y;
        if (y - edge) * direction <= 0. {
            passes[i] = [a, b, edge, edge];
        } else {
            let cross = a + (b - a) * ((edge - x) / (y - x));
            passes[i] = [a, cross, edge, edge];
            passes.insert(i + 1, [cross, b, edge, y]);
            break;
        }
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


pub(crate) fn encoded(values: Result<impl IntoIterator<Item = f64>>, size: &mut usize) -> *mut u8 {
    let Ok(values) = values else {
        *size = 0;
        return std::ptr::null_mut();
    };
    let bytes: Vec<_> = values.into_iter().flat_map(f64::to_le_bytes).collect();
    *size = bytes.len();
    Box::into_raw(bytes.into_boxed_slice()) as *mut u8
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


#[cfg(test)]
mod tests {
    use super::join_front;

    #[test]
    fn tilted_restart_clears_the_band_width_without_filling_the_rest() {
        for direction in [-1., 1.] {
            let x = |value: f64| value * direction;
            let mut passes = vec![[3., 4., x(70.), x(150.)]];
            join_front(&mut passes, [1., x(90.)], Some(x(110.)), direction < 0.);
            assert_eq!(passes, [[3., 3.5, x(110.), x(110.)], [3.5, 4., x(110.), x(150.)]]);
        }
    }

    #[test]
    fn hold_spans_reading_checkpoints_and_keeps_the_original_finish_time() {
        let mut passes = vec![[1., 2., 0., 4.], [2., 3., 4., 12.]];
        join_front(&mut passes, [1., 8.], None, false);
        assert_eq!(passes, [[1., 2., 8., 8.], [2., 2.5, 8., 8.], [2.5, 3., 8., 12.]]);
    }

    #[test]
    fn repeated_notes_and_new_attacks_after_a_rest_restart_the_band() {
        let mut passes = vec![[1., 2., 2., 4.], [2., 3., 2., 4.]];
        join_front(&mut passes, [1., 5.], None, false);
        assert_eq!(passes, [[1., 2., 5., 5.], [2., 3., 2., 4.]]);
        let mut after_rest = vec![[4., 5., 3., 8.]];
        join_front(&mut after_rest, [3., 5.], None, false);
        assert_eq!(after_rest, [[4., 5., 3., 8.]]);
    }
}
