//! Lower locally timed animation declarations to ordered shader calls.
use super::{channels, hold, one, Call, Curve, Result};
use crate::timeline::Rate;
use channels::{OPACITY, POSITION, ROTATION, SCALE};
use serde::{Deserialize, Serialize};
use std::{cmp::Ordering, rc::Rc};

#[derive(Deserialize, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Patch {
    position: Option<[f64; 2]>,
    scale: Option<[f64; 2]>,
    skew: Option<[f64; 2]>,
    rotation: Option<f64>,
    opacity: Option<f64>,
    border: Option<f64>,
    fill: Option<u32>,
    outline: Option<u32>,
}

#[derive(Deserialize, Serialize)]
#[serde(untagged)]
enum Scale {
    Scalar(f64),
    Pair([f64; 2]),
    Zoom {
        note: f64,
        duration: f64,
        exponent: f64,
    },
}

#[derive(Deserialize, Serialize)]
#[serde(
    tag = "type",
    rename_all = "camelCase",
    rename_all_fields = "camelCase",
    deny_unknown_fields
)]
enum Motion {
    Tween {
        target: Patch,
    },
    Transform {
        #[serde(default)]
        pivot: [f64; 2],
        offset: Option<[f64; 2]>,
        scale: Option<Scale>,
        rotation: Option<f64>,
        opacity: Option<f64>,
        #[serde(default)]
        parent_pivot: bool,
    },
    FadeIn,
    FadeOut,
    Jump {
        height: Option<f64>,
    },
    Slide {
        offset: [f64; 2],
        entering: bool,
        #[serde(default = "hold")]
        fast_reveal: bool,
    },
    ScalePulse {
        #[serde(default)]
        pivot: [f64; 2],
        peak: Option<f64>,
        peak_at: Option<f64>,
    },
    DriftOut {
        #[serde(default)]
        pivot: [f64; 2],
        offset: Option<[f64; 2]>,
        scale: Option<f64>,
        #[serde(default)]
        linear_travel: bool,
    },
    CurveIn {
        #[serde(default)]
        pivot: [f64; 2],
        offset: Option<[f64; 2]>,
        bend: Option<[f64; 2]>,
        scale: Option<f64>,
        rotation: Option<f64>,
    },
    Glyph {
        effect: String,
        parameters: Vec<f64>,
        #[serde(deserialize_with = "channels::read")]
        channels: u32,
    },
}

#[derive(Clone, Serialize, Deserialize)]
#[serde(try_from = "Motion")]
pub(in crate::portable_scene) struct Program {
    pub effect: String,
    pub options: u32,
    pub parameters: Vec<f64>,
    #[serde(skip_serializing)]
    default_curve: Rate,
    #[serde(serialize_with = "channels::write")]
    channels: u32,
}

impl Program {
    fn new(effect: &str, options: u32, mask: u32, parameters: Vec<f64>) -> Self {
        Self {
            effect: effect.to_owned(),
            options,
            parameters,
            channels: mask,
            default_curve: Rate::Linear,
        }
    }

    pub(in crate::portable_scene) fn is_zoom(&self) -> bool {
        self.effect == "Transform" && (self.options & 2) != 0 && self.parameters.len() == 11
    }

    pub(in crate::portable_scene) fn is_shader_motion(&self) -> bool {
        !matches!(
            self.effect.as_str(),
            "Tween"
                | "Transform"
                | "Translation"
                | "FadeIn"
                | "FadeOut"
                | "Jump"
                | "Slide"
                | "ScalePulse"
                | "DriftOut"
                | "CurveIn"
        )
    }

    pub(in crate::portable_scene) fn allows_wipe_merge(&self) -> bool {
        if self.is_shader_motion() || self.is_zoom() {
            return true;
        }
        match self.effect.as_str() {
            "Jump" | "FadeIn" | "FadeOut" | "Slide" | "ScalePulse" => true,
            "DriftOut" => (self.options & 1) == 0,
            "Tween" => (self.channels & !(POSITION | SCALE | OPACITY)) == 0,
            _ => false,
        }
    }

    pub(in crate::portable_scene) fn with_zoom_prefix(&self, prefix: f64) -> Self {
        let mut copy = self.clone();
        if copy.is_zoom() {
            copy.parameters[9] *= prefix;
        }
        copy
    }
}

impl TryFrom<Motion> for Program {
    type Error = &'static str;
    fn try_from(motion: Motion) -> Result<Self> {
        motion.program()
    }
}

impl Motion {
    fn program(self) -> Result<Program> {
        let smooth = matches!(
            self,
            Self::Slide { .. }
                | Self::DriftOut { .. }
                | Self::CurveIn { .. }
                | Self::ScalePulse { .. }
        );
        let mut program = match self {
            Self::Tween { target: p } => {
                let mut values = Vec::new();
                let mut mask = 0;
                let mut add = |bit, data: &[f64]| {
                    mask |= 1u32 << bit;
                    values.extend_from_slice(data);
                };
                for (i, pair) in [p.position, p.scale, p.skew].into_iter().enumerate() {
                    if let Some(pair) = pair {
                        add(i, &pair);
                    }
                }
                for (i, scalar) in [p.rotation, p.opacity, p.border].into_iter().enumerate() {
                    if let Some(v) = scalar {
                        add(i + 3, &[v]);
                    }
                }
                for (i, color) in [p.fill, p.outline].into_iter().enumerate() {
                    if let Some(c) = color {
                        if c > 0xffffff {
                            return Err("tween colors must be 24-bit RGB");
                        }
                        add(
                            i + 6,
                            &[16, 8, 0].map(|shift| f64::from((c >> shift) & 255u32)),
                        );
                    }
                }
                Program::new("Tween", mask, mask, values)
            }
            Self::Transform {
                pivot: [x, y],
                offset,
                scale,
                rotation,
                opacity,
                parent_pivot,
            } => {
                let linear = scale.is_none() && rotation.is_none();
                let mask = u32::from(offset.is_some() || !linear)
                    | u32::from(scale.is_some()) << 1
                    | u32::from(rotation.is_some()) << 3
                    | u32::from(opacity.is_some()) << 4;
                let [dx, dy] = offset.unwrap_or_default();
                let factors = match scale {
                    Some(Scale::Scalar(k)) => [k, k],
                    Some(Scale::Pair(pair)) => pair,
                    _ => [1., 1.],
                };
                let mut values = vec![
                    x,
                    y,
                    dx,
                    dy,
                    factors[0],
                    factors[1],
                    rotation.unwrap_or(0.),
                    opacity.unwrap_or(1.),
                ];
                let mut options = u32::from(!parent_pivot && !linear);
                if let Some(Scale::Zoom {
                    note,
                    duration,
                    exponent,
                }) = scale
                {
                    if note <= 0. {
                        return Err("zoom requires a positive note duration");
                    }
                    options |= 2;
                    values.extend([note, duration, exponent]);
                }
                Program::new(
                    if linear { "Translation" } else { "Transform" },
                    options,
                    mask,
                    values,
                )
            }
            Self::FadeIn => Program::new("FadeIn", 0, OPACITY, vec![]),
            Self::FadeOut => Program::new("FadeOut", 0, OPACITY, vec![]),
            Self::Jump { height } => Program::new(
                "Jump",
                0,
                POSITION,
                vec![height.unwrap_or(12.), std::f64::consts::PI],
            ),
            Self::Slide {
                offset: [x, y],
                entering,
                fast_reveal,
            } => Program::new(
                "Slide",
                0,
                POSITION | OPACITY,
                vec![x, y, entering.into(), fast_reveal.into()],
            ),
            Self::ScalePulse {
                pivot: [x, y],
                peak,
                peak_at,
            } => {
                let peak = peak.unwrap_or(1.1);
                let peak_at = peak_at.unwrap_or(0.5);
                if peak <= 0. || !(0. < peak_at && peak_at < 1.) {
                    return Err("invalid scale pulse");
                }
                Program::new("ScalePulse", 0, POSITION | SCALE, vec![x, y, peak, peak_at])
            }
            Self::DriftOut {
                pivot: [x, y],
                offset,
                scale,
                linear_travel,
            } => {
                let [dx, dy] = offset.unwrap_or([0., -36.]);
                let scale = scale.unwrap_or(0.96);
                if scale <= 0. {
                    return Err("drift scale must be positive");
                }
                Program::new(
                    "DriftOut",
                    0,
                    POSITION | SCALE | OPACITY,
                    vec![x, y, dx, dy, scale, linear_travel.into()],
                )
            }
            Self::CurveIn {
                pivot: [x, y],
                offset,
                bend,
                scale,
                rotation,
            } => {
                let [dx, dy] = offset.unwrap_or([-40., 24.]);
                let [bx, by] = bend.unwrap_or([20., -36.]);
                let scale = scale.unwrap_or(0.85);
                let rotation = rotation.unwrap_or(-12.);
                if scale <= 0. {
                    return Err("curve entrance scale must be positive");
                }
                Program::new(
                    "CurveIn",
                    0,
                    POSITION | SCALE | ROTATION | OPACITY,
                    vec![x, y, dx, dy, bx, by, scale, rotation],
                )
            }
            Self::Glyph {
                effect,
                parameters,
                channels,
            } => {
                let count = if effect == "stroke_flash" {
                    2
                } else {
                    super::super::glyph_args(&effect)?
                };
                if count != parameters.len() {
                    return Err("invalid glyph motion parameters");
                }
                Program::new(&effect, 0, channels, parameters)
            }
        };
        if smooth {
            program.default_curve = Rate::Smooth;
        }
        Ok(program)
    }
}

#[derive(Deserialize, Serialize)]
#[serde(rename_all = "camelCase")]
pub(in crate::portable_scene) struct Clip {
    #[serde(skip_serializing_if = "Option::is_none")]
    motion: Option<Motion>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub motion_ref: Option<usize>,
    pub at: f64,
    pub duration: f64,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub compose: bool,
    #[serde(default = "hold", skip_serializing_if = "is_true")]
    pub hold: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub curve: Option<Curve>,
    #[serde(default = "one", skip_serializing_if = "is_one")]
    pub progress_scale: f64,
    #[serde(default, skip_serializing_if = "is_zero")]
    pub progress_offset: f64,
}

impl Clip {
    #[allow(clippy::too_many_arguments)]
    pub(in crate::portable_scene) fn by_ref(
        motion_ref: usize,
        at: f64,
        duration: f64,
        compose: bool,
        hold: bool,
        curve: Option<Curve>,
        progress_scale: f64,
        progress_offset: f64,
    ) -> Self {
        Self {
            motion: None,
            motion_ref: Some(motion_ref),
            at,
            duration,
            compose,
            hold,
            curve,
            progress_scale,
            progress_offset,
        }
    }
}

fn is_true(v: &bool) -> bool {
    *v
}
fn is_one(v: &f64) -> bool {
    *v == 1.
}
fn is_zero(v: &f64) -> bool {
    *v == 0.
}

#[derive(Deserialize, Serialize)]
pub(in crate::portable_scene) struct Timeline {
    #[serde(default)]
    pub origin: f64,
    pub clips: Vec<Clip>,
}

impl Timeline {
    pub(super) fn read(input: &mut crate::hook_index::Reader<'_>) -> Result<Self> {
        let origin = input.time()?;
        let count = input.u32()? as usize;
        if count > input.0.len() / 24 {
            return Err("invalid packed motion clip count");
        }
        let mut clips = Vec::with_capacity(count);
        for _ in 0..count {
            let motion_ref = Some(input.u32()? as usize);
            let flags = input.u32()?;
            if flags & !0xff0f != 0 {
                return Err("invalid packed motion clip flags");
            }
            let at = input.time()?;
            let duration = input.time()?;
            let progress_offset = if flags & 4 != 0 { input.time()? } else { 0. };
            let progress_scale = if flags & 8 != 0 { input.time()? } else { 1. };
            let curve = match flags >> 8 {
                0 => None,
                n @ 1..=7 => Some(Curve::Named(
                    [
                        Rate::Linear,
                        Rate::Smooth,
                        Rate::Smoother,
                        Rate::EaseIn,
                        Rate::EaseOut,
                        Rate::EaseInOut,
                        Rate::Jump,
                    ][n as usize - 1],
                )),
                8 => {
                    let n = input.u32()? as usize;
                    if n > input.0.len() / 16 {
                        return Err("invalid packed motion curve length");
                    }
                    let knots = (0..n)
                        .map(|_| Ok([input.time()?, input.time()?]))
                        .collect::<Result<Vec<_>>>()?;
                    Some(Curve::Knots(knots))
                }
                _ => return Err("unknown packed motion curve"),
            };
            clips.push(Clip {
                motion: None,
                motion_ref,
                at,
                duration,
                compose: flags & 1 != 0,
                hold: flags & 2 == 0,
                curve,
                progress_scale,
                progress_offset,
            });
        }
        Ok(Self { origin, clips })
    }

    pub(super) fn calls(mut self, programs: &[Program]) -> Result<Rc<Vec<Call>>> {
        self.clips.sort_by(|a, b| {
            a.compose.cmp(&b.compose).then_with(|| {
                if a.compose {
                    Ordering::Equal
                } else {
                    a.at.partial_cmp(&b.at).unwrap_or(Ordering::Equal)
                }
            })
        });
        self.clips
            .into_iter()
            .enumerate()
            .map(|(index, c)| {
                let p = match (c.motion, c.motion_ref) {
                    (Some(m), None) => m.program()?,
                    (None, Some(i)) => programs
                        .get(i)
                        .ok_or("invalid animation definition index")?
                        .clone(),
                    _ => return Err("animation clip requires either motion or motionRef"),
                };
                let start = self.origin + c.at;
                if !start.is_finite() || c.duration <= 0. {
                    return Err("invalid authored motion interval");
                }
                Ok(Call {
                    effect: p.effect,
                    options: p.options,
                    parameters: p.parameters,
                    channels: p.channels,
                    start,
                    duration: c.duration,
                    hold: c.hold,
                    captured: None,
                    capture_base: false,
                    capture_at_start: index != 0 && !c.compose,
                    samples: vec![],
                    note_pulse: false,
                    curve: c.curve.unwrap_or(Curve::Named(p.default_curve)),
                    progress_scale: c.progress_scale,
                    progress_offset: c.progress_offset,
                })
            })
            .collect::<Result<Vec<_>>>()
            .map(Rc::new)
    }
}

/// # Safety
/// Input spans len bytes of motion JSON; free the returned status and JSON with kara_free_bytes.
#[no_mangle]
unsafe extern "C" fn kara_authored_motion(ptr: *const u8, len: usize, out: &mut usize) -> *mut u8 {
    let result = serde_json::from_slice::<Motion>(std::slice::from_raw_parts(ptr, len))
        .map_err(|e| e.to_string())
        .and_then(|m| m.program().map_err(String::from));
    crate::ass::response(result, out)
}
