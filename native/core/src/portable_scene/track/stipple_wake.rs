//! Emit stipple particles as the painted front crosses the glyph's ink.
use super::{
    Draw, Error, Font, PlacedCell, Role, Source, TrackLayout, TrackLine, cell_placement, wipe::Wipe,
};
use crate::{
    clips::WipePath,
    path,
    portable_scene::{
        Motion, identity,
        layers::Layer,
        stipple::{Grid, Paint, Raster, SplitMix64, TIME_BINS, color_rgba},
    },
};
use serde::Deserialize;

const MAX_DOTS: usize = 900;

fn one() -> f64 {
    1.
}
fn default_lifetime() -> f64 {
    0.55
}
fn default_true() -> bool {
    true
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub(super) struct Wake {
    #[serde(default)]
    pub colors: Vec<u32>,
    #[serde(default = "one")]
    pub density: f64,
    #[serde(default = "one")]
    pub spread: f64,
    #[serde(default = "default_lifetime")]
    pub lifetime: f64,
    #[serde(default = "one")]
    pub size: f64,
    #[serde(default)]
    pub seed: u64,
    #[serde(default = "default_true")]
    pub include_ruby: bool,
    #[serde(default)]
    pub particle_shape: Option<path::ParticleShape>,
}

impl Wake {
    pub(super) fn validate(&self) -> Result<(), Error> {
        if !self.density.is_finite() || self.density <= 0. {
            return Err("StippleWake density must be positive and finite".into());
        }
        if !self.spread.is_finite() || self.spread <= 0. {
            return Err("StippleWake spread must be positive and finite".into());
        }
        if !self.lifetime.is_finite() || self.lifetime <= 0. {
            return Err("StippleWake lifetime must be positive and finite".into());
        }
        if !self.size.is_finite() || self.size <= 0. {
            return Err("StippleWake size must be positive and finite".into());
        }
        Ok(())
    }
}

struct WakeDot {
    x: f32,
    y: f32,
    vx0: f32,
    vy0: f32,
    drag: f32,
    t_spawn: f32,
    life: f32,
    radius: f32,
    sway_phase: f32,
    sway_amp: f32,
    color_idx: u32,
    alpha_peak: f32,
}

impl WakeDot {
    fn packed(&self) -> [f32; 12] {
        [
            self.x,
            self.y,
            self.vx0,
            self.vy0,
            self.drag,
            self.t_spawn,
            self.life,
            self.radius,
            self.sway_phase,
            self.sway_amp,
            self.color_idx as f32,
            self.alpha_peak,
        ]
    }

    fn bounds(&self, [t0, t1]: [f32; 2], lift_scale: f32) -> Option<[[f32; 2]; 2]> {
        let a0 = (t0 - self.t_spawn).max(0.);
        let a1 = (t1 - self.t_spawn).min(self.life);
        if a1 < 0. || a0 > self.life || a1 < a0 {
            return None;
        }
        let d0 = (1. - (-self.drag * a0).exp()) / self.drag;
        let d1 = (1. - (-self.drag * a1).exp()) / self.drag;
        let x0 = self.x + self.vx0 * d0;
        let x1 = self.x + self.vx0 * d1;
        let y0 = self.y + self.vy0 * d0;
        let y1 = self.y + self.vy0 * d1;
        let pad_x = self.sway_amp * (a1 / self.life) + self.radius * 1.05 + 1.5;
        let pad_y = self.radius * 1.05 + 1.5;
        Some([
            [x0.min(x1) - pad_x, x0.max(x1) + pad_x],
            [
                y0.min(y1) - lift_scale * a1.powf(1.4) - pad_y,
                y0.max(y1) - lift_scale * a0.powf(1.4) + pad_y,
            ],
        ])
    }
}

fn build_palette(wipe: &Wipe, wake: &Wake) -> Vec<[f32; 4]> {
    if !wake.colors.is_empty() {
        return wake.colors.iter().map(|&c| color_rgba(c)).collect();
    }
    let sung = color_rgba(wipe.color);
    let accent = color_rgba(wipe.front_color.unwrap_or(0xd977_5700));
    let sand = [
        (sung[0] * 0.62 + accent[0] * 0.38).min(1.),
        (sung[1] * 0.62 + accent[1] * 0.38).min(1.),
        (sung[2] * 0.56 + accent[2] * 0.44).min(1.),
        sung[3],
    ];
    vec![sung, accent, sand]
}

struct Candidate {
    x: f32,
    y: f32,
    time: f64,
    ruby: bool,
}

struct Reservoir<T> {
    seen: usize,
    limit: usize,
    picks: Vec<T>,
}

impl<T> Reservoir<T> {
    fn new(limit: usize) -> Self {
        Self {
            seen: 0,
            limit,
            picks: Vec::with_capacity(limit),
        }
    }

    fn add(&mut self, item: T, rng: &mut SplitMix64) {
        self.seen += 1;
        if self.picks.len() < self.limit {
            self.picks.push(item);
        } else {
            let slot = rng.index(self.seen);
            if slot < self.limit {
                self.picks[slot] = item;
            }
        }
    }
}

pub(super) struct Emission<'a> {
    pub(super) spec: &'a Wake,
    fonts: &'a [&'a Font<'a>],
    candidates: Reservoir<Candidate>,
    rng: SplitMix64,
}

impl<'a> Emission<'a> {
    pub(super) fn new(spec: &'a Wake, line: &TrackLine, fonts: &'a [&'a Font<'a>]) -> Self {
        let seed = spec.seed.wrapping_mul(0x9e37_79b9_7f4a_7c15)
            ^ (line.record as u64).wrapping_mul(0xbf58_476d_1ce4_e5b9)
            ^ line.display[0].to_bits();
        let count = ((line.layout.body.cells.len() as f64) * 58. * spec.density).round() as usize;
        Self {
            spec,
            fonts,
            candidates: Reservoir::new(count.clamp(48, MAX_DOTS)),
            rng: SplitMix64::new(seed),
        }
    }

    pub(super) fn sample(
        &mut self,
        role: &Role,
        cell: &PlacedCell,
        line: &TrackLine,
    ) -> Result<Vec<[f64; 2]>, Error> {
        let draw = role.draw(cell, line, line.display, role.base);
        let Some(shape) = draw.shape else {
            return Ok(Vec::new());
        };
        let contours = match &shape.source {
            Source::Text(text) => text.contours(self.fonts).map_err(Error::Message)?,
            Source::Guide(path) => path.to_vec(),
            _ => return Ok(Vec::new()),
        };
        let bounds = path::bounds(&contours);
        if bounds[2] <= 0. || bounds[3] <= 0. {
            return Ok(Vec::new());
        }
        let raster = Raster::new(&contours, bounds)?;
        let mut pixels = Reservoir::new(self.candidates.limit.min(256));
        for (i, xy) in raster.pixels().filter(|(i, _)| raster.filled(*i)) {
            for _ in 0..if raster.edge(i) { 3 } else { 1 } {
                pixels.add(xy, &mut self.rng);
            }
        }
        Ok(pixels.picks)
    }

    pub(super) fn collect(&mut self, points: &[[f64; 2]], sweep: Sweep<'_>) {
        let Sweep {
            path,
            projection: [slope, pivot],
            local_y,
            ruby,
            display: [first, stop],
            transform: [a, b, c, d, tx, ty],
        } = sweep;
        for &p @ [x, y] in points {
            let coordinate = p[usize::from(local_y)] + slope * (y - pivot);
            if let Some(time) = path
                .crossing(coordinate)
                .map(|t| first + t)
                .filter(|t| (first..stop).contains(t))
            {
                self.candidates.add(
                    Candidate {
                        x: (a * x + c * y + tx) as f32,
                        y: (b * x + d * y + ty) as f32,
                        time,
                        ruby,
                    },
                    &mut self.rng,
                );
            }
        }
    }

    pub(super) fn draw(
        self,
        plan: &TrackLayout,
        line: &TrackLine,
        wipe: &Wipe,
    ) -> Result<Option<Draw>, Error> {
        let Self {
            spec: wake,
            mut rng,
            candidates,
            ..
        } = self;
        let candidates = candidates.picks;
        let Some(first) = candidates.iter().map(|c| c.time).min_by(f64::total_cmp) else {
            return Ok(None);
        };
        let em_scale = plan.style.size.clamp(24., 180.) as f32 / 64.;
        let palette = build_palette(wipe, wake);
        let spread = wake.spread as f32 * em_scale;
        let life_base = wake.lifetime as f32;
        let size_scale = wake.size as f32 * em_scale;
        let dir_sign = if wipe.reverse { 1. } else { -1. };
        let mut duration = 0.0f32;
        let mut dots = Vec::with_capacity(candidates.len());

        for c in candidates {
            let life = life_base * rng.uniform(0.72, 1.28);
            let spawn = (c.time - first) as f32;
            duration = duration.max(spawn + life);

            let (vx0, vy0) = if plan.vertical {
                let mut vx = rng.uniform(-145., -32.) * spread;
                if rng.next_f32() < 0.22 {
                    vx = rng.uniform(6., 34.) * spread;
                }
                let vy = (dir_sign * 82. + rng.approx_normal(34.)) * spread;
                (vx, vy)
            } else {
                let vx = (dir_sign * 82. + rng.approx_normal(34.)) * spread;
                let mut vy = rng.uniform(-145., -32.) * spread;
                if rng.next_f32() < 0.22 {
                    vy = rng.uniform(6., 34.) * spread;
                }
                (vx, vy)
            };

            let radius = if c.ruby {
                rng.uniform(0.80, 1.65) * size_scale
            } else {
                rng.uniform(1.00, 2.55) * size_scale
            };
            let color_slot = if palette.len() == 1 {
                0
            } else if palette.len() == 3 && wake.colors.is_empty() {
                let roll = rng.next_f32();
                if roll < 0.56 {
                    0
                } else if roll < 0.86 {
                    1
                } else {
                    2
                }
            } else {
                rng.index(palette.len())
            };

            dots.push(WakeDot {
                x: c.x + rng.uniform(-0.45, 0.45),
                y: c.y + rng.uniform(-0.45, 0.45),
                vx0,
                vy0,
                drag: rng.uniform(2.5, 4.0),
                t_spawn: spawn,
                life,
                radius,
                sway_phase: rng.uniform(0., std::f32::consts::TAU),
                sway_amp: rng.uniform(2.5, 8.0) * spread,
                color_idx: (color_slot * 4) as u32,
                alpha_peak: rng.uniform(0.68, 0.96),
            });
        }

        if !duration.is_finite() || duration <= 0. {
            return Err("StippleWake duration is outside the shader range".into());
        }
        let stop = first + f64::from(duration);
        let lift_scale = 6.0 * em_scale;

        let grid = Grid::new(&dots, TIME_BINS, |dot, p| {
            dot.bounds(p.map(|t| t * duration), lift_scale)
        })?;
        let mut data = vec![duration];
        data.extend(grid.header());
        data.extend([0., 0., 0., lift_scale]);
        data.extend(dots.iter().flat_map(WakeDot::packed));
        data[8] = data.len() as f32;
        data.extend(palette.into_iter().flatten());
        let motion =
            Layer::transitions(line.transitions.line.iter(), [0.; 2], [1.; 2], 0.).map(|layer| {
                Motion::Layers {
                    layers: vec![layer],
                }
            });
        grid.draw(Paint {
            window: [first, stop],
            transform: identity(),
            motion,
            shader: include_str!("../../../shaders/stipple_wake.glsl"),
            data,
            offsets: [9, 10],
            mask: wake.particle_shape.as_ref(),
        })
        .map(Some)
    }
}

pub(super) struct Sweep<'a> {
    pub path: &'a WipePath,
    pub projection: [f64; 2],
    pub local_y: bool,
    pub ruby: bool,
    pub display: [f64; 2],
    pub transform: [f64; 6],
}

impl Sweep<'_> {
    pub(super) fn placement(role: &Role, cell: &PlacedCell, line: &TrackLine) -> [f64; 6] {
        cell_placement(cell, line, &role.style, &[], false).0
    }
}
