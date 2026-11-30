//! Alternate the star quadrants within each separately painted colour stream.
use super::Plan;
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(super) enum Kind {
    Sparkle,
    Twinkle,
    TwinkleClassic,
}

impl Kind {
    pub(super) fn named(name: &str) -> Option<Self> {
        serde::Deserialize::deserialize(
            serde::de::value::StrDeserializer::<serde::de::value::Error>::new(name),
        )
        .ok()
    }
}

pub(super) fn budget() -> usize {
    512
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct Burst {
    pub(super) kind: Kind,
    #[serde(default)]
    pub(super) seed: i64,
    pub(super) count: usize,
    #[serde(default = "budget")]
    pub(super) max_particles: usize,
    #[serde(rename = "box")]
    pub(super) bounds: [f64; 2],
    pub(super) size: f64,
    pub(super) duration: f64,
    #[serde(default)]
    pub(super) exiting: bool,
}

#[derive(Serialize)]
pub(crate) struct Star {
    pub index: usize,
    pub variant: usize,
    #[serde(flatten)]
    pub plan: Plan,
}

impl Burst {
    pub(crate) fn stars(self, palette: usize) -> Result<Vec<Star>, &'static str> {
        if self.count > self.max_particles || self.max_particles == 0 {
            return Err("karaoke particle budget exceeded before construction");
        }
        if palette == 0
            || self.size <= 0.
            || self.duration < 0.
            || self.bounds.iter().any(|v| *v < 0.)
        {
            return Err("invalid star burst dimensions or palette");
        }
        let [width, height] = self.bounds;
        let size = self.size;
        let mut stars = Vec::new();
        for variant in 0..palette.min(self.count) {
            let mut previous = None;
            for index in (variant..self.count).step_by(palette) {
                let seed = (self.seed as u32)
                    .wrapping_add((index / palette) as u32)
                    .wrapping_add((variant as u32).wrapping_mul(0x9e37));
                let [x, mut y, angle, shrink, jitter, a, b] =
                    crate::transitions::scatter::samples(seed);
                let (sprite, effect, delay, duration, offset, rotation, parameters) = match self
                    .kind
                {
                    Kind::TwinkleClassic => {
                        let duration = 0.30 + 0.15 * shrink;
                        (
                            "twinkle_classic",
                            "particle_twinkle",
                            angle * (self.duration - duration).max(0.) * 0.8,
                            duration,
                            [(x - 0.5) * width * 0.95, (y - 0.5) * height * 0.85],
                            angle * 120. - 30.,
                            vec![size * (0.65 + 0.70 * shrink)],
                        )
                    }
                    Kind::Twinkle | Kind::Sparkle => {
                        let split = 0.62 / 0.92;
                        let left = x < 0.5;
                        let quadrant = (left, y < split);
                        if previous == Some(quadrant) {
                            y = [a, b]
                                .into_iter()
                                .find(|v| (left, *v < split) != quadrant)
                                .unwrap_or({
                                    if y < split {
                                        split + (1. - split) * a
                                    } else {
                                        split * b
                                    }
                                });
                        }
                        previous = Some((left, y < split));
                        let (name, factor) = if matches!(self.kind, Kind::Sparkle) {
                            ("sparkle", 3.2)
                        } else {
                            ("twinkle", 1.8)
                        };
                        let travel = size * factor;
                        let delay = if self.exiting { 1. - x } else { x } * 0.35 + jitter * 0.09;
                        (
                            name,
                            "particle_star",
                            delay,
                            self.duration - delay,
                            [(x - 0.5) * width, (0.92 * y - 0.62) * height],
                            angle * 90.,
                            vec![
                                (shrink - 0.5) * 0.35 * travel,
                                -(0.30 + 0.70 * y) * 0.45 * travel,
                                size * (0.65 + 0.70 * angle),
                                0.85 - 0.30 * shrink,
                            ],
                        )
                    }
                };
                let plan = Plan {
                    sprite,
                    effect,
                    delay,
                    duration,
                    offset,
                    rotation,
                    parameters,
                    raster_size: size.ceil().max(1.),
                    offset_bounds: [[0.; 2]; 2],
                    peak_scale: 1.,
                };
                if let Some(plan) = plan.finish()? {
                    stars.push(Star {
                        index,
                        variant,
                        plan,
                    });
                }
            }
        }
        Ok(stars)
    }
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Request {
    #[serde(flatten)]
    burst: Burst,
    palette_size: usize,
}

/// # Safety
/// ptr is len readable JSON bytes. Free the returned status-prefixed bytes with their reported length.
#[no_mangle]
pub unsafe extern "C" fn kara_star_burst(ptr: *const u8, len: usize, out: *mut usize) -> *mut u8 {
    let result = serde_json::from_slice::<Request>(std::slice::from_raw_parts(ptr, len))
        .map_err(|e| e.to_string())
        .and_then(|r| r.burst.stars(r.palette_size).map_err(str::to_owned))
        .and_then(|p| serde_json::to_value(p).map_err(|e| e.to_string()));
    crate::ass::response(result, &mut *out)
}
