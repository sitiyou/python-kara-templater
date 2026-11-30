//! Seek an immutable set of animation clips. Host callbacks receive the
//! captured state and progress for each write; the engine owns evaluation order.
mod bound;
pub(crate) mod samples;
mod state;
use std::slice;

#[derive(Clone, Copy, serde::Deserialize, serde::Serialize, Default)]
#[serde(rename_all = "camelCase")]
pub(crate) enum Rate {
    #[default]
    Linear,
    Smooth,
    Smoother,
    EaseIn,
    EaseOut,
    EaseInOut,
    Jump,
}

impl Rate {
    pub(crate) fn at(self, p: f64) -> f64 {
        match self {
            Self::Linear => p,
            Self::Smooth => p * p * (3. - 2. * p),
            Self::Smoother => p.powf(3.) * (p * (p * 6. - 15.) + 10.),
            Self::EaseIn => p * p,
            Self::EaseOut => 1. - (1. - p).powi(2),
            Self::EaseInOut if p < 0.5 => 2. * p * p,
            Self::EaseInOut => 1. - 2. * (1. - p).powi(2),
            Self::Jump => (std::f64::consts::PI * p).sin(),
        }
    }
}

/// Fraction of the slide offset and incoming opacity at the local clip progress.
pub(crate) fn slide_factors(p: f64, eased: f64, entering: bool, fast_reveal: bool) -> (f64, f64) {
    let distance = if entering { 1. - eased } else { eased };
    let alpha = if entering && fast_reveal {
        (4. * p).min(1.)
    } else {
        1. - distance
    };
    (distance, alpha)
}

#[repr(C)]
#[derive(Clone, Copy)]
pub struct Clip {
    start: f64,
    duration: f64,
    flags: u32,
    channels: u32,
}
impl Clip {
    fn hold(&self) -> bool {
        self.flags & 1 != 0
    }
    fn compose(&self) -> bool {
        self.flags & 2 != 0
    }
    fn end(&self) -> f64 {
        seconds(self.start + self.duration)
    }
}

pub(super) fn seconds(t: f64) -> f64 {
    // Above 2^19 seconds all adjacent doubles are farther than 1e-10 apart.
    round_decimal(t, 1e10, 524288.)
}

pub(crate) fn round_decimal(t: f64, factor: f64, exact_above: f64) -> f64 {
    if t.abs() >= exact_above {
        return t;
    }
    let scaled = t.abs() * factor;
    let rounded = if scaled.fract() == 0.5 {
        // Multiplication can round a value on either side onto the half.
        let residual = t.abs().mul_add(factor, -scaled);
        if residual < 0. {
            scaled.floor()
        } else if residual > 0. {
            scaled.ceil()
        } else {
            scaled.round_ties_even()
        }
    } else {
        scaled.round_ties_even()
    };
    (rounded / factor).copysign(t)
}

/// # Safety
/// ptr must contain count initialized Clip values.
#[no_mangle]
pub unsafe extern "C" fn kara_clip_conflict(ptr: *const Clip, count: usize) -> u32 {
    if count < 2 {
        return 0;
    }
    conflict(slice::from_raw_parts(ptr, count))
}

fn conflict(clips: &[Clip]) -> u32 {
    for (i, a) in clips.iter().enumerate() {
        if a.compose() {
            continue;
        }
        for b in &clips[i + 1..] {
            let conflict = a.channels & b.channels;
            if conflict != 0
                && !b.compose()
                && seconds(a.start).max(seconds(b.start)) < a.end().min(b.end())
            {
                return conflict;
            }
        }
    }
    0
}

struct Plan<F>(F);

impl<F: FnMut(usize, usize, usize, f64)> Plan<F> {
    fn prefix(
        &mut self,
        clips: &[Clip],
        indices: &[usize],
        target: usize,
        time: f64,
        sequential: bool,
    ) {
        for &i in indices {
            let clip = &clips[i];
            let start = seconds(clip.start);
            let finished = time >= clip.end();
            if time < start || finished && !clip.hold() {
                continue;
            }
            let p = if finished {
                1.
            } else {
                (seconds(time - start) / clip.duration).min(1.)
            };
            (self.0)(target, if sequential { target } else { i }, i, p);
        }
    }
}

fn plan(clips: &[Clip], time: f64, write: impl FnMut(usize, usize, usize, f64)) {
    let time = seconds(time);
    let result = clips.len();
    let mut order: Vec<_> = (0..result)
        .filter(|&i| !clips[i].compose() && seconds(clips[i].start) <= time)
        .collect();
    order.sort_by(|&i, &j| {
        clips[i]
            .start
            .partial_cmp(&clips[j].start)
            .unwrap_or(std::cmp::Ordering::Equal)
    });
    let sequential = order
        .windows(2)
        .all(|pair| clips[pair[0]].end() <= seconds(clips[pair[1]].start));
    let mut plan = Plan(write);
    if !sequential {
        for (j, &i) in order.iter().enumerate() {
            plan.prefix(clips, &order[..j], i, seconds(clips[i].start), false);
        }
    }
    plan.prefix(clips, &order, result, time, sequential);
    for (i, clip) in clips.iter().enumerate() {
        if clip.compose() {
            let elapsed = seconds(time - clip.start);
            if elapsed >= 0. && (clip.hold() || time < clip.end()) {
                (plan.0)(result, result, i, (elapsed / clip.duration).min(1.));
            }
        }
    }
}

/// # Safety
/// ptr spans count clips and len is writable. Release the returned list of
/// (u32 target, source, clip, f64 progress) records using kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_timeline_plan(
    ptr: *const Clip,
    count: usize,
    time: f64,
    len: *mut usize,
) -> *mut u8 {
    let clips = if count == 0 {
        &[]
    } else {
        slice::from_raw_parts(ptr, count)
    };
    let mut data = Vec::new();
    plan(clips, time, |target, source, index, p| {
        for id in [target, source, index] {
            data.extend((id as u32).to_le_bytes());
        }
        data.extend(p.to_le_bytes());
    });
    let data = data.into_boxed_slice();
    *len = data.len();
    Box::into_raw(data) as *mut u8
}

/// Clip clocks can originate on different nodes of the same leaf's ancestry.
#[repr(C)]
pub struct WindowClip {
    origin: f64,
    start: f64,
    end: f64,
    flags: u32, // varies, compositional, holds after end
    _reserved: u32,
}

pub(super) struct Interval {
    pub first: f64,
    pub stop: f64,
    pub active: Vec<u32>,
    pub composed: bool,
}

pub(super) fn intervals(first: f64, stop: f64, clips: &[WindowClip]) -> Vec<Interval> {
    let mut bounds = vec![first, stop];
    for c in clips {
        for t in [seconds(c.origin + c.start), seconds(c.origin + c.end)] {
            if first < t && t < stop {
                bounds.push(t);
            }
        }
    }
    bounds.sort_unstable_by(f64::total_cmp);
    bounds.dedup();
    let mut intervals = Vec::new();
    for pair in bounds.windows(2) {
        let mut active = Vec::new();
        let mut composed = false;
        for (i, c) in clips.iter().enumerate() {
            let t = seconds(pair[0] - c.origin);
            if t >= seconds(c.start) {
                let running = t < seconds(c.end);
                if running && c.flags & 1 != 0 {
                    active.push(i as u32);
                }
                composed |= c.flags & 2 != 0 && (running || c.flags & 4 != 0);
            }
        }
        intervals.push(Interval {
            first: pair[0],
            stop: pair[1],
            active,
            composed,
        });
    }
    intervals
}

/// # Safety
/// ptr contains count aligned clock records and len is writable. Free the
/// returned sequence of (first, stop, composed, count, indices) with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_motion_intervals(
    ptr: *const WindowClip,
    count: usize,
    first: f64,
    stop: f64,
    len: *mut usize,
) -> *mut u8 {
    let clips = if count == 0 {
        &[]
    } else {
        slice::from_raw_parts(ptr, count)
    };
    if first > stop
        || !first.is_finite()
        || !stop.is_finite()
        || clips.iter().any(|c| {
            !c.origin.is_finite() || !c.start.is_finite() || !c.end.is_finite() || c.start > c.end
        })
    {
        *len = 0;
        return std::ptr::null_mut();
    }
    let mut bytes = Vec::new();
    for w in intervals(first, stop, clips) {
        bytes.extend(w.first.to_le_bytes());
        bytes.extend(w.stop.to_le_bytes());
        bytes.extend(u32::from(w.composed).to_le_bytes());
        bytes.extend((w.active.len() as u32).to_le_bytes());
        for id in w.active {
            bytes.extend(id.to_le_bytes());
        }
    }
    *len = bytes.len();
    Box::into_raw(bytes.into_boxed_slice()) as *mut u8
}
