//! Evaluate declarative clips directly against immutable capture slots. The ABI
//! groups scalar components by alphabetical channel name, matching Clip.channels.
use super::{plan, Clip, Rate};
use std::slice;

const WIDTH: usize = 19;
type Values = [f64; WIDTH];
// blur, border, face_opacity, fill, opacity, outline, position, rotation, scale, shadow, skew.
const OFFSETS: [usize; 12] = [0, 1, 2, 3, 6, 7, 10, 12, 13, 15, 17, WIDTH];
const OPACITY: u32 = 1 << 4;
const POSITION: u32 = 1 << 6;

#[repr(C)]
pub struct Operation {
    kind: u32,
    rate: u32,
    targets: Values,
}

impl Operation {
    fn apply(&self, incoming: Values, state: &mut Values, p: f64, mask: u32) -> Option<()> {
        let q = match self.rate {
            0 => p,
            1 => Rate::Smooth.at(p),
            2 => Rate::Smoother.at(p),
            _ => return None,
        };
        let args = &self.targets;
        match self.kind {
            0 if mask < 1 << 11 => {
                for (bit, bounds) in OFFSETS.windows(2).enumerate() {
                    if mask & (1 << bit) == 0 {
                        continue;
                    }
                    for i in bounds[0]..bounds[1] {
                        let v = incoming[i] + (args[i] - incoming[i]) * q;
                        if !v.is_finite() {
                            return None;
                        }
                        state[i] = match bit {
                            0 | 1 if v < 0. => return None,
                            2 | 4 if !(0. ..=1.).contains(&v) => return None,
                            3 | 5 => v.round_ties_even().clamp(0., 255.),
                            _ => v,
                        };
                    }
                }
            }
            1 | 2 if mask == OPACITY => {
                state[6] = incoming[6] * if self.kind == 1 { q } else { 1. - q };
            }
            3 if mask == POSITION => {
                state[10] = incoming[10];
                state[11] = incoming[11];
                if p != 0. && p != 1. {
                    state[11] -= args[0] * Rate::Jump.at(p);
                }
            }
            4..=6 if mask == POSITION | OPACITY => {
                let (distance, alpha) = super::slide_factors(p, q, self.kind != 4, self.kind == 6);
                state[10] = incoming[10] + args[0] * distance;
                state[11] = incoming[11] + args[1] * distance;
                state[6] = incoming[6] * alpha;
            }
            _ => return None,
        }
        (state[10].is_finite() && state[11].is_finite() && (0. ..=1.).contains(&state[6]))
            .then_some(())
    }
}

/// Interpolate a single sparse target at an already eased (possibly extrapolated) progress.
/// # Safety
/// base, targets and out each span WIDTH aligned doubles.
#[no_mangle]
pub unsafe extern "C" fn kara_interpolate_state(
    base: *const Values,
    targets: *const Values,
    mask: u32,
    progress: f64,
    out: *mut Values,
) -> bool {
    let op = Operation {
        kind: 0,
        rate: 0,
        targets: *targets,
    };
    let mut result = *base;
    if op.apply(*base, &mut result, progress, mask).is_none() {
        return false;
    }
    *out = result;
    true
}

/// Return the written channel mask, or -1 on an invalid sampled state.
/// # Safety
/// clips and ops span count aligned records (or count is zero). base and out
/// each span WIDTH doubles. Only a successful seek writes the result.
#[no_mangle]
pub unsafe extern "C" fn kara_sample_timeline(
    clips: *const Clip,
    ops: *const Operation,
    count: usize,
    base: *const Values,
    time: f64,
    out: *mut Values,
) -> i32 {
    if count == 0 {
        return 0;
    }
    let clips = slice::from_raw_parts(clips, count);
    let ops = slice::from_raw_parts(ops, count);
    let mut states = vec![*base; count + 1];
    let mut written = 0;
    plan(clips, time, |target, source, index, p| {
        if written < 0 {
            return;
        }
        let incoming = states[source];
        let mask = clips[index].channels;
        if ops[index]
            .apply(incoming, &mut states[target], p, mask)
            .is_none()
        {
            written = -1;
        } else if target == count {
            written |= mask as i32;
        }
    });
    if written > 0 {
        *out = states[count];
    }
    written
}
