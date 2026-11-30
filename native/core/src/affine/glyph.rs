//! Seekable CPU sampling of the glyph programs used by continuous Hook playback.
use super::State;
use std::{f64::consts::PI, slice, str};

pub(crate) fn arity(name: &str) -> Option<usize> {
    Some(match name {
        "stretch_halo" | "tilt_pop" | "glow_echo" | "converge_out" | "ScalePulse" => 4,
        "scatter_out" => 6,
        "utopia_out" => 7,
        "char_drip" | "glow" | "spin_flip" | "stretch" | "utopia_in" | "assemble_in"
        | "dissolve_out" | "transition_fade" => 3,
        _ => return crate::particles::arity(name),
    })
}

#[derive(Clone, Copy)]
enum Step {
    Identity,
    Local([f64; 8]),
    ShearY(f64, [f64; 2]),
    ChildRotation(f64, [f64; 2]),
}

impl Step {
    fn apply(self, state: State) -> State {
        match self {
            Self::Identity => state,
            Self::Local(args) => state.local(args),
            Self::ShearY(slope, [x, y]) => {
                let mut next = state;
                let (a, b) = state.matrix().point(x, y);
                next.ky += slope;
                let (c, d) = next.matrix().point(x, y);
                next.x = next.x + a - c;
                next.y = next.y + b - d;
                next
            }
            Self::ChildRotation(angle, [x, y]) => {
                let child = State::from([0., 0., 1., 1., 0., 0., 0., 1.])
                    .local([0., 0., 1., 1., angle, 1., x, y]);
                state.compose(child)
            }
        }
    }

    // Custom host states can evaluate pivot corrections using an overridden affine basis.
    fn encode(self) -> [f64; 9] {
        let mut out = [0.; 9];
        match self {
            Self::Identity => (),
            Self::Local(values) => {
                out[0] = 1.;
                out[1..].copy_from_slice(&values);
            }
            Self::ShearY(v, [x, y]) | Self::ChildRotation(v, [x, y]) => {
                out[..4].copy_from_slice(&[
                    if matches!(self, Self::ShearY(..)) {
                        2.
                    } else {
                        3.
                    },
                    v,
                    x,
                    y,
                ]);
            }
        }
        out
    }
}

fn smooth(p: f64) -> f64 {
    p * p * (3. - 2. * p)
}

fn steps(name: &str, p: f64, params: &[f64]) -> Option<[Step; 2]> {
    if params.len() != arity(name)? {
        return None;
    }
    if let Some(local) = crate::particles::sample(name, p, params) {
        return Some([Step::Local(local), Step::Identity]);
    }
    let (x, y) = (params[0], params[1]);
    let entering = params[2] != 0.;
    let q = smooth(p);
    let release = 1. - q;
    let mut next = Step::Identity;
    let mut local = [
        0.,
        0.,
        1.,
        1.,
        0.,
        if entering { (4. * p).min(1.) } else { release },
        x,
        y,
    ];
    match name {
        "tilt_pop" | "utopia_in" => {
            if p == 1. {
                return Some([Step::Identity; 2]);
            }
            let scale = if p < 0.8 {
                1.3 * p / 0.8
            } else {
                1. + 0.3 * (1. - p) / 0.2
            };
            local[2] = scale;
            local[3] = scale;
            local[5] = (p / 0.8).min(1.);
            if name == "tilt_pop" {
                local[6..].copy_from_slice(&params[2..]);
                next = Step::Local([
                    0.,
                    0.,
                    1.,
                    1.,
                    -19. * (1. - p).powi(2) + 4. * (PI * p).sin(),
                    1.,
                    x,
                    y,
                ]);
            }
        }
        "char_drip" | "spin_flip" => {
            let flip = name == "spin_flip";
            let v = if entering { p } else { 1. - p };
            if flip {
                local[2] = v;
                local[3] = v;
            }
            local[5] = if flip { v } else { f64::from(v > 0.) };
            if v != 0. {
                let slope = 89f64.to_radians().min((1. - v) * PI / 2.).tan();
                if slope != 0. {
                    next = Step::ShearY(if entering == flip { -slope } else { slope }, [x, y]);
                }
            }
        }
        "glow" | "glow_echo" | "stretch" | "stretch_halo" => {
            let stretch = matches!(name, "stretch" | "stretch_halo");
            local[2] =
                1. + (if stretch { 2.2 } else { 0.6 }) * (if entering { release } else { q });
            if entering {
                local[5] = (p * if stretch { 4. } else { 3. }).min(1.);
            }
            if name == "stretch_halo" {
                local[5] *= if entering {
                    release.powf(1.5)
                } else {
                    0.9 * (PI * q).sin()
                };
            } else if let Some(&echo) = params.get(3) {
                local[0] = echo * (1. + (if entering { -0.25 } else { 0.9 }) * q) * local[2];
                local[5] = if entering {
                    release * release.max(0.).sqrt()
                } else {
                    (PI * q).sin()
                };
            }
        }
        "scatter_out" => {
            let opacity = (1. - p).powi(2);
            local[..6].copy_from_slice(&[
                params[3] * (1. - opacity),
                params[4] * (1. - opacity),
                1. - 0.4 * p,
                1. - 0.4 * p,
                params[5] * p,
                opacity,
            ]);
        }
        "converge_out" => {
            local[0] = params[3] * q;
            local[2] = 1. - 0.2 * q;
            local[3] = local[2];
        }
        "utopia_out" => {
            let h = if p <= 0.5 {
                (PI * p).sin()
            } else {
                1. + (PI * (p - 0.5)).sin()
            };
            local[..6].copy_from_slice(&[
                -h * params[3],
                (PI * p / 2.).sin() * params[3],
                (1. - p) * (PI * p).cos(),
                1. - p,
                0.,
                1. - p,
            ]);
            if params[4] != 0. {
                local[4] = -180. * p;
            } else {
                next = Step::ChildRotation(-180. * p, [params[5], params[6]]);
            }
        }
        "assemble_in" => local[5] = ((q - 0.45) / 0.55).max(0.),
        "dissolve_out" => local[5] = 1. - smooth((p / 0.55).min(1.)),
        "ScalePulse" => {
            let peak = params[3];
            if !(0. < peak && peak < 1.) {
                return None;
            }
            let phase = (p / peak).min((1. - p) / (1. - peak));
            local[2] = 1. + (params[2] - 1.) * phase;
            local[3] = local[2];
            local[5] = 1.;
        }
        "transition_fade" => (),
        _ => return None,
    }
    Some([Step::Local(local), next])
}

pub(crate) fn sample(name: &str, state: State, p: f64, params: &[f64]) -> Option<State> {
    Some(
        steps(name, p, params)?
            .into_iter()
            .fold(state, |s, step| step.apply(s)),
    )
}

/// # Safety
/// The name is UTF-8. Each input record holds eight pose doubles, progress and n parameters.
/// Output holds eight doubles per sample, or 18 when the caller applies custom state operations.
#[no_mangle]
pub unsafe extern "C" fn kara_glyph_samples(
    name: *const u8,
    len: usize,
    input: *const u8,
    out: *mut f64,
    count: usize,
    n: usize,
    custom: u32,
) -> i32 {
    let Ok(name) = str::from_utf8(slice::from_raw_parts(name, len)) else {
        return -1;
    };
    if arity(name) != Some(n) {
        return -1;
    }
    // Host records may be unaligned. Reuse scratch space for the full declared arity.
    let mut params = vec![0.; n];
    for i in 0..count {
        let start = input.cast::<f64>().add(i * (9 + n));
        let read = |j| start.add(j).read_unaligned();
        let state = State::from(std::array::from_fn(read));
        let p = read(8);
        for (j, param) in params.iter_mut().enumerate() {
            *param = read(9 + j);
        }
        if !p.is_finite() || params.iter().any(|v| !v.is_finite()) {
            return -1;
        }
        if custom != 0 {
            let Some(plan) = steps(name, p, &params) else {
                return -1;
            };
            for (j, step) in plan.into_iter().enumerate() {
                out.add(i * 18 + j * 9)
                    .cast::<[f64; 9]>()
                    .write(step.encode());
            }
        } else {
            let Some(value) = sample(name, state, p, &params) else {
                return -1;
            };
            let values = value.values();
            if values.iter().any(|v| !v.is_finite()) {
                return -1;
            }
            out.add(i * 8).cast::<[f64; 8]>().write(values);
        }
    }
    0
}
