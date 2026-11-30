//! Plan the origin, lifetime and local trajectory of a karaoke ornament.
pub(crate) mod lyrics;
mod motion;
pub(crate) mod schedule;
pub(crate) mod stars;
pub(crate) use motion::{arity, bounds, sample, shader};
use serde::{Deserialize, Serialize};
use std::f64::consts::PI;

#[derive(Deserialize, Clone, Copy)]
#[serde(rename_all = "snake_case")]
enum Kind {
    Ripple,
    Note,
    AssembleIn,
    DissolveOut,
    Petal,
    Snow,
    SnowSolid,
}

impl Kind {
    fn named(name: &str) -> Option<Self> {
        serde::Deserialize::deserialize(
            serde::de::value::StrDeserializer::<serde::de::value::Error>::new(name),
        )
        .ok()
    }
}
#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct Request {
    kind: Kind,
    #[serde(default)]
    seed: i64,
    #[serde(default)]
    index: usize,
    size: f64,
    em: f64,
    #[serde(rename = "box")]
    bounds: [f64; 2],
    pub(crate) duration: f64,
    #[serde(default)]
    entering: bool,
    #[serde(default)]
    exiting: bool,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct Plan {
    pub sprite: &'static str,
    pub raster_size: f64,
    pub effect: &'static str,
    pub parameters: Vec<f64>,
    pub delay: f64,
    pub duration: f64,
    pub offset: [f64; 2],
    pub rotation: f64,
    offset_bounds: [[f64; 2]; 2],
    peak_scale: f64,
}
impl Request {
    pub(crate) fn plan(self) -> Result<Option<Plan>, &'static str> {
        let Self {
            kind,
            seed,
            index,
            size,
            em,
            bounds: [width, height],
            duration,
            entering,
            exiting,
        } = self;
        if size <= 0.
            || em <= 0.
            || duration < 0.
            || width < 0.
            || height < 0.
            || entering && exiting
        {
            return Err("invalid particle size, interval or phase");
        }
        let [x, phase, angle, depth, drift, ..] = crate::transitions::scatter::samples(seed as u32);
        let sprite = match kind {
            Kind::Note => "note",
            Kind::Petal => "petal",
            Kind::Snow => "snow",
            Kind::SnowSolid => "snow_solid",
            Kind::Ripple => "ripple",
            Kind::AssembleIn => "assemble_in",
            Kind::DissolveOut => "dissolve_out",
        };
        let mut plan = Plan {
            sprite,
            raster_size: (size * if matches!(kind, Kind::Ripple) { 4. } else { 1. })
                .ceil()
                .max(1.),
            effect: "",
            parameters: Vec::new(),
            delay: 0.,
            duration,
            offset: [0.; 2],
            rotation: 0.,
            offset_bounds: [[0.; 2]; 2],
            peak_scale: 1.,
        };
        match kind {
            Kind::Ripple => {
                plan.effect = "particle_ring";
                plan.delay = index as f64 * 0.15;
                plan.parameters = vec![size * 3.6];
            }
            Kind::Note => {
                plan.effect = "particle_note";
                plan.delay = angle * duration * 0.35;
                plan.offset = [(x - 0.5) * width * 0.8, -0.35 * height];
                plan.rotation = (phase - 0.5) * 28.;
                plan.parameters = vec![phase, size, size * (0.70 + 0.60 * x)];
            }
            Kind::AssembleIn | Kind::DissolveOut => {
                plan.effect = "particle_fragment";
                plan.delay = angle * if entering { 0.09 } else { 0.07 };
                plan.offset = [(x - 0.5) * width * 0.9, (depth - 0.5) * height * 0.8];
                let radial = 2.2 * em * (0.6 + 0.5 * depth);
                let (s, c) = (phase * 2. * PI).sin_cos();
                let [dx, dy] = [c * radial, s * 0.7 * radial];
                plan.parameters = vec![
                    dx,
                    dy,
                    (angle - 0.5) * 240.,
                    0.75 * size,
                    f64::from(entering),
                ];
            }
            Kind::Petal | Kind::Snow | Kind::SnowSolid => {
                let snow = !matches!(kind, Kind::Petal);
                plan.effect = "particle_fall";
                plan.delay = angle * if snow { 0.16 } else { 0.11 };
                let mut x0 = (x - 0.5) * if entering || exiting { 0.85 } else { 0.7 };
                let mut x1 = x0;
                let (y0, y1) = if snow {
                    let y1 = if entering {
                        x0 += (drift - 0.5) * 0.6;
                        0.35 + 0.2 * depth
                    } else if exiting {
                        x0 += (drift - 0.5) * 0.5;
                        x1 += 0.35 + 0.6 * drift;
                        0.45 + 0.3 * phase
                    } else {
                        (depth - 0.5) * 0.6
                    };
                    (-0.68 - 0.22 * phase, y1)
                } else if entering {
                    x0 += (drift - 0.5) * 0.7;
                    (-0.6 - 0.3 * phase, (depth - 0.5) * 0.55)
                } else {
                    let y0 = if exiting {
                        (depth - 0.5) * 0.55
                    } else {
                        -0.25 - 0.3 * depth
                    };
                    if exiting {
                        x1 += 0.5 + 0.9 * drift;
                    }
                    (y0, y0 + if exiting { 0.55 } else { 0.4 } + 0.3 * phase)
                };
                let (cycles, swing, peak, spin) = if snow {
                    (
                        0.35 + 0.45 * drift,
                        0.75 + 0.65 * depth,
                        0.70 + 0.50 * depth,
                        80. + 140. * drift,
                    )
                } else {
                    (
                        0.9 + 0.9 * drift,
                        0.8 + 0.7 * depth,
                        0.72 + 0.55 * depth,
                        160. + 240. * drift,
                    )
                };
                let (x0, y0, x1, y1) = (x0 * width, y0 * height, x1 * width, y1 * height);
                let swing = size * swing;
                plan.parameters = vec![
                    x0,
                    y0,
                    x1,
                    y1,
                    phase,
                    swing,
                    cycles,
                    size * peak,
                    360. * angle,
                    if depth >= 0.5 { spin } else { -spin },
                    f64::from(snow),
                    f64::from(entering),
                    f64::from(exiting),
                ];
            }
        }
        plan.duration -= plan.delay;
        plan.finish()
    }
}

impl Plan {
    fn finish(mut self) -> Result<Option<Self>, &'static str> {
        (self.offset_bounds, self.peak_scale) =
            bounds(self.effect, &self.parameters).ok_or("invalid particle parameters")?;
        Ok((self.duration > 0.).then_some(self))
    }
}

/// # Safety
/// ptr spans len bytes of JSON. Release the status-prefixed result using its returned length.
#[no_mangle]
pub unsafe extern "C" fn kara_particle_plan(
    ptr: *const u8,
    len: usize,
    out: *mut usize,
) -> *mut u8 {
    let result = serde_json::from_slice::<Request>(std::slice::from_raw_parts(ptr, len))
        .map_err(|e| e.to_string())
        .and_then(|r| r.plan().map_err(str::to_owned))
        .and_then(|p| serde_json::to_value(p).map_err(|e| e.to_string()));
    super::ass::response(result, &mut *out)
}
