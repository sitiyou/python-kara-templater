//! Reduce a captured timeline to its constant pose or one affine interpolation.
use super::{Call, Layer, Pose};
use crate::affine::{glyph, Pose as Matrix, State};
use crate::portable_scene::{Curve, Draw, Motion, Rate, Result};
use crate::timeline::seconds;
use std::rc::Rc;

pub(in crate::portable_scene) struct Span {
    pub matrix: [f64; 6],
    pub alpha: f64,
    pub motion: Option<Motion>,
}

impl Call {
    // Both samples use the same capture ordering as applyComposed. A moving
    // call can change translation, scale and alpha while retaining its basis axes.
    fn endpoints(&self, base: [f64; 8], held: bool, end: bool, channels: u32) -> Option<[f64; 8]> {
        let mut result = base;
        let target = held || end;
        match self.effect.as_str() {
            "SamplePose" if self.parameters.is_empty() => {}
            "Translation" if self.parameters.len() == 8 => {
                result[0] += self.parameters[2];
                result[1] += self.parameters[3];
                result[7] *= self.parameters[7];
            }
            "FadeIn" | "FadeOut" if self.parameters.is_empty() => {
                result[7] *= f64::from(target == (self.effect == "FadeIn"));
            }
            "Slide" if held => {
                let &[dx, dy, entering, _] = self.parameters.as_slice() else {
                    return None;
                };
                if entering <= 0. {
                    result[0] += dx;
                    result[1] += dy;
                    result[7] = 0.;
                }
            }
            "Tween" if channels & !19 == 0 => {
                let mut values = self.parameters.iter();
                for (i, bit) in [(0, 1), (1, 1), (2, 2), (3, 2), (7, 16)] {
                    if channels & bit != 0 {
                        let &v = values.next()?;
                        if target {
                            result[i] = v;
                        }
                    }
                }
                if values.next().is_some() {
                    return None;
                }
            }
            "ScalePulse" => {
                let &[_, _, peak, at] = self.parameters.as_slice() else {
                    return None;
                };
                if peak <= 0. || !(at > 0. && at < 1.) {
                    return None;
                }
                if !held && end {
                    result = glyph::sample("ScalePulse", State::from(base), at, &self.parameters)?
                        .values();
                }
            }
            _ if held => {
                result =
                    glyph::sample(&self.effect, State::from(base), 1., &self.parameters)?.values()
            }
            _ => return None,
        }
        Some(result)
    }
}

pub(in crate::portable_scene) fn span(
    layers: &[Rc<Layer>],
    draw: &Draw,
    time: f64,
) -> Result<Option<Span>> {
    let mut world = [(Matrix::from(draw.transform), draw.opacity); 2];
    let mut moving: Option<&Call> = None;
    for layer in layers {
        let mut state = [layer.base.geometry(); 2];
        for call in layer.calls.iter() {
            if seconds(time - call.start) < 0. {
                continue;
            }
            let held = time >= seconds(call.start + call.duration);
            if held && !call.hold {
                continue;
            }
            let channels = call.channels;
            if channels & !31 != 0
                || call.progress_offset != 0.
                || call.progress_scale != 1.
                || !matches!(call.curve, Curve::Named(ref r) if !matches!(r, Rate::Jump))
                || call.options != 0 && call.effect != "Tween"
                || !call.parameters.iter().all(|v| (*v as f32).is_finite())
            {
                return Ok(None);
            }
            if !held && !matches!(call.effect.as_str(), "Translation" | "SamplePose") {
                if !matches!(
                    call.effect.as_str(),
                    "ScalePulse" | "Tween" | "FadeIn" | "FadeOut"
                ) || moving.replace(call).is_some()
                {
                    return Ok(None);
                }
            } else if moving.is_some()
                && call.capture_at(time, &layer.base).is_none()
                && !matches!(
                    call.effect.as_str(),
                    "Translation" | "ScalePulse" | "FadeIn" | "FadeOut" | "Tween" | "tilt_pop"
                )
            {
                return Ok(None);
            }
            for (index, current) in state.iter_mut().enumerate() {
                let base = call
                    .capture_at(time, &layer.base)
                    .map_or(*current, Pose::geometry);
                let Some(result) = call.endpoints(base, held, index == 1, channels) else {
                    return Ok(None);
                };
                for (i, bit) in [1, 1, 2, 2, 4, 4, 8, 16].into_iter().enumerate() {
                    if channels & bit != 0 {
                        current[i] = result[i];
                    }
                }
            }
        }
        for ((matrix, alpha), pose) in world.iter_mut().zip(state) {
            *matrix = matrix.compose(State::from(pose).matrix());
            *alpha *= pose[7];
        }
    }
    let [(start, a), (end, b)] = world;
    if ![a, b].iter().all(|v| (0. ..=1.).contains(v)) {
        return Ok(None);
    }
    let motion = moving.map(|c| Motion::Tween {
        start: Some(c.start),
        duration: Some(c.duration),
        transform: Some(end.values()),
        opacity: Some(b),
        curve: c.curve.clone(),
        peak: if c.effect == "ScalePulse" {
            c.parameters[3]
        } else {
            0.
        },
        fast_reveal: false,
    });
    Ok(Some(Span {
        matrix: start.values(),
        alpha: a,
        motion,
    }))
}
