//! Freeze the channels left by earlier declared motions at a call's start.
use super::{Call, Curve, Pose, Result};
use crate::affine::{glyph, State};
use crate::timeline::seconds;
use std::rc::Rc;

fn weight(curve: &Curve, p: f64) -> Result<f64> {
    Ok(match curve {
        Curve::Named(rate) => rate.at(p),
        Curve::Knots(knots) => {
            let t = p.clamp(0., 1.);
            let i = knots.partition_point(|v| v[0] < t).max(1);
            let &[a, x] = knots.get(i - 1).ok_or("invalid piecewise motion curve")?;
            let &[b, y] = knots.get(i).ok_or("invalid piecewise motion curve")?;
            if b <= a {
                return Err("invalid piecewise motion curve");
            }
            x + (y - x) * (t - a) / (b - a)
        }
    })
}

impl Pose {
    fn channel_mut(&mut self, bit: usize) -> &mut [f64] {
        match bit {
            0 => &mut self.position,
            1 => &mut self.scale,
            2 => &mut self.skew,
            3 => std::slice::from_mut(&mut self.rotation),
            4 => std::slice::from_mut(&mut self.opacity),
            5 => std::slice::from_mut(&mut self.border),
            6 => &mut self.fill,
            _ => &mut self.outline,
        }
    }

    pub(super) fn set_geometry(&mut self, state: State) {
        let [x, y, sx, sy, kx, ky, angle, alpha] = state.values();
        self.position = [x, y];
        self.scale = [sx, sy];
        self.skew = [kx, ky];
        self.rotation = angle;
        self.opacity = alpha;
    }
}

impl Call {
    fn sample_pose(&self, base: &Pose, p: f64, mask: u32) -> Result<Pose> {
        let mut result = base.clone();
        let p = self.progress_offset + self.progress_scale * p;
        let q = weight(&self.curve, p)?;
        let params = self.parameters.as_slice();
        match (self.effect.as_str(), params) {
            ("SamplePose", []) => (),
            ("FadeIn", []) => result.opacity *= q,
            ("FadeOut", []) => result.opacity *= 1. - q,
            ("stroke_flash", [width, window]) => {
                [result.opacity, result.border] =
                    crate::transitions::ornament::flash_ink(*width, *window, p);
            }
            ("Jump", [height, pi]) => {
                if p != 0. && p != 1. {
                    result.position[1] -= height * (pi * p).sin();
                }
            }
            ("Translation", [_, _, dx, dy, _, _, _, alpha]) => {
                result.position[0] += dx;
                result.position[1] += dy;
                result.opacity *= alpha;
            }
            ("Transform", [px, py, dx, dy, sx, sy, rotation, alpha, zoom @ ..]) => {
                let scale = match (self.options & 2, zoom) {
                    (0, []) => 1.,
                    (2, [note, duration, exponent]) if *note > 0. => {
                        let elapsed = p * duration;
                        let distance = if elapsed <= *note {
                            1. - (elapsed / note).min(1.)
                        } else {
                            ((elapsed - note) / 0.30).min(1.)
                        };
                        1. + 0.10 * (1. - distance.powf(*exponent))
                    }
                    _ => return Err("invalid layer transform parameters"),
                };
                let op = if self.options & 1 != 0 { 1 } else { 2 };
                result.set_geometry(State::from(base.geometry()).sample(
                    op,
                    [
                        *dx,
                        *dy,
                        sx * scale,
                        sy * scale,
                        *rotation,
                        *alpha,
                        *px,
                        *py,
                    ],
                ));
            }
            ("DriftOut", [px, py, dx, dy, end_scale, linear_travel]) => {
                let travel = if *linear_travel > 0. { p } else { q };
                let factor = 1. + (end_scale - 1.) * q;
                result.set_geometry(State::from(base.geometry()).local([
                    dx * travel,
                    dy * travel,
                    factor,
                    factor,
                    0.,
                    1. - q,
                    *px,
                    *py,
                ]));
            }
            ("CurveIn", [px, py, dx, dy, bx, by, scale, rotation]) => {
                let k = 1. - q;
                let bend = 2. * q * k;
                let factor = scale + (1. - scale) * q;
                result.set_geometry(State::from(base.geometry()).local([
                    dx * k.powi(2) + bx * bend,
                    dy * k.powi(2) + by * bend,
                    factor,
                    factor,
                    rotation * k,
                    q,
                    *px,
                    *py,
                ]));
            }
            ("AffineTween", [a, b, c, d, x, y, alpha, peak, fast]) => {
                let w = if *peak > 0. && *peak < 1. {
                    weight(
                        &self.curve,
                        (p / peak).min((1. - p) / (1. - peak)).clamp(0., 1.),
                    )?
                } else {
                    q
                };
                let lerp = |a: f64, b: f64| a + (b - a) * w;
                let m = State::from(base.geometry()).matrix();
                let basis = crate::affine::Pose::from([
                    lerp(m.a, *a),
                    lerp(m.b, *b),
                    lerp(m.c, *c),
                    lerp(m.d, *d),
                    lerp(m.x, *x),
                    lerp(m.y, *y),
                ]);
                let opacity_weight = if *fast > 0. {
                    (4. * p).clamp(0., 1.)
                } else {
                    w
                };
                result.set_geometry(State::decompose(
                    basis,
                    base.opacity + (alpha - base.opacity) * opacity_weight,
                    false,
                ));
            }
            ("Slide", [dx, dy, entering, fast]) => {
                let (distance, alpha) =
                    crate::timeline::slide_factors(p, q, *entering != 0., *fast != 0.);
                result.position[0] += dx * distance;
                result.position[1] += dy * distance;
                result.opacity *= alpha;
            }
            ("ScalePulse", [x, y, peak, at]) if *at > 0. && *at < 1. && *peak > 0. => {
                if p != 0. && p != 1. {
                    let phase = if p <= *at {
                        p / at
                    } else {
                        (1. - p) / (1. - at)
                    };
                    let factor = 1. + (peak - 1.) * weight(&self.curve, phase)?;
                    result.set_geometry(
                        State::from(base.geometry())
                            .local([0., 0., factor, factor, 0., 1., *x, *y]),
                    );
                }
            }
            ("Tween", params) => {
                let mut values = params.iter();
                for bit in 0..8 {
                    if mask & (1 << bit) == 0 {
                        continue;
                    }
                    for v in result.channel_mut(bit) {
                        let target = *values.next().ok_or("invalid tween capture parameters")?;
                        if bit >= 6 {
                            let start = (*v * 255.).round_ties_even();
                            *v = (start + (target - start) * q)
                                .round_ties_even()
                                .clamp(0., 255.)
                                / 255.;
                        } else {
                            *v += (target - *v) * q;
                        }
                    }
                }
                if values.next().is_some() {
                    return Err("invalid tween capture parameters");
                }
            }
            (name, params) => {
                let state = glyph::sample(name, State::from(base.geometry()), p, params)
                    .ok_or("motion requires an explicit captured pose")?;
                result.set_geometry(state);
                if let ("stretch_halo", [_, _, entering, width]) = (name, params) {
                    result.border =
                        crate::transitions::ornament::stretch_pen(*entering != 0., p, *width);
                }
            }
        }
        result.validate()?;
        Ok(result)
    }
}

pub(super) fn at(base: &Pose, calls: &[Call], time: f64) -> Result<Pose> {
    let mut pose = base.clone();
    let time = seconds(time);
    for call in calls {
        let start = seconds(call.start);
        let held = time >= seconds(call.start + call.duration);
        if time < start || held && !call.hold {
            continue;
        }
        if call.duration <= 0. {
            return Err("invalid motion duration");
        }
        let p = if held {
            1.
        } else {
            (seconds(time - start) / call.duration).min(1.)
        };
        let mask = call.channels;
        let input = call.capture_at(time, base).unwrap_or(&pose);
        let mut value = call.sample_pose(input, p, mask)?;
        for bit in 0..8 {
            if mask & (1 << bit) != 0 {
                pose.channel_mut(bit)
                    .copy_from_slice(value.channel_mut(bit));
            }
        }
    }
    Ok(pose)
}

pub(super) fn resolve(base: &Pose, mut calls: Rc<Vec<Call>>) -> Result<Rc<Vec<Call>>> {
    if calls.iter().any(|c| c.capture_at_start) {
        let calls = Rc::make_mut(&mut calls);
        for i in 0..calls.len() {
            if !calls[i].capture_at_start {
                continue;
            }
            if calls[i].has_capture() {
                return Err("motion has conflicting capture settings");
            }
            let snapshot = at(base, &calls[..i], calls[i].start)?;
            if snapshot == *base {
                calls[i].capture_base = true;
            } else {
                calls[i].captured = Some(snapshot);
            }
            calls[i].capture_at_start = false;
        }
    }
    Ok(calls)
}
