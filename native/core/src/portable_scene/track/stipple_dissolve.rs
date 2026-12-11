//! Dissolve swept lyric glyphs into matte stipple particles that drift and scatter away.
use super::{
    Draw, Error, Font, Role, TrackLayout, TrackLine,
    effects::{Animations, Bindings},
    stipple_emission::{Samples, Sweep, glyph_raster},
};
use crate::{
    path,
    portable_scene::{
        Motion, ShaderPaint, identity,
        layers::Layer,
        stipple::{Grid, Paint, Shader, TIME_BINS, color_rgba},
    },
};
use serde::Deserialize;

const MAX_DOTS: usize = 960;

fn default_delay() -> f64 {
    0.22
}
fn default_feather() -> f64 {
    0.14
}
fn default_drift() -> [f64; 2] {
    [52., -76.]
}
fn default_lifetime() -> f64 {
    1.1
}
fn one() -> f64 {
    1.
}
fn default_true() -> bool {
    true
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub(super) struct Dissolve {
    #[serde(default = "default_delay")]
    pub delay: f64,
    #[serde(default = "default_feather")]
    pub feather: f64,
    #[serde(default)]
    pub colors: Vec<u32>,
    #[serde(default = "one")]
    pub density: f64,
    #[serde(default = "default_drift")]
    pub drift: [f64; 2],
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

impl Dissolve {
    pub(super) fn validate(&self) -> Result<(), Error> {
        if !self.delay.is_finite() || self.delay < 0. {
            return Err("StippleDissolve delay must be non-negative and finite".into());
        }
        if !self.feather.is_finite() || self.feather <= 0. {
            return Err("StippleDissolve feather must be positive and finite".into());
        }
        if !self.density.is_finite() || self.density <= 0. {
            return Err("StippleDissolve density must be positive and finite".into());
        }
        if !self.drift[0].is_finite() || !self.drift[1].is_finite() {
            return Err("StippleDissolve drift must be finite".into());
        }
        if !self.spread.is_finite() || self.spread < 0. {
            return Err("StippleDissolve spread must be non-negative and finite".into());
        }
        if !self.lifetime.is_finite() || self.lifetime <= 0. {
            return Err("StippleDissolve lifetime must be positive and finite".into());
        }
        if !self.size.is_finite() || self.size <= 0. {
            return Err("StippleDissolve size must be positive and finite".into());
        }
        Ok(())
    }

    pub(super) fn peel_paint(
        &self,
        segments: &[[f64; 4]],
        projection: [f64; 2],
        vertical: bool,
    ) -> Option<ShaderPaint> {
        self.paint(segments, projection, vertical, [self.delay, self.feather])
    }

    fn paint(
        &self,
        segments: &[[f64; 4]],
        projection: [f64; 2],
        vertical: bool,
        [delay, duration]: [f64; 2],
    ) -> Option<ShaderPaint> {
        if segments.is_empty() {
            return None;
        }
        let mut params = Vec::with_capacity(6 + segments.len() * 4);
        params.extend_from_slice(&[
            delay as f32,
            duration as f32,
            projection[0] as f32,
            projection[1] as f32,
            if vertical { 1. } else { 0. },
            segments.len() as f32,
        ]);
        params.extend(segments.iter().flatten().map(|&v| v as f32));
        Some(ShaderPaint {
            program: Shader::Peel.program(),
            parameters: params.into(),
            mask: None,
            border: 0.,
        })
    }
}

struct DissolveDot {
    x: f32,
    y: f32,
    vx0: f32,
    vy0: f32,
    drag: f32,
    t_release: f32,
    life: f32,
    radius: f32,
    curl_phase: f32,
    curl_amp: f32,
    color_idx: u32,
    alpha_peak: f32,
}

impl DissolveDot {
    fn packed(&self) -> [f32; 12] {
        [
            self.x,
            self.y,
            self.vx0,
            self.vy0,
            self.drag,
            self.t_release,
            self.life,
            self.radius,
            self.curl_phase,
            self.curl_amp,
            self.color_idx as f32,
            self.alpha_peak,
        ]
    }

    fn bounds(&self, [t0, t1]: [f32; 2], lift_scale: f32) -> Option<[[f32; 2]; 2]> {
        let raw0 = t0 - self.t_release;
        let raw1 = t1 - self.t_release;
        if raw1 < 0. || raw0 > self.life || raw1 < raw0 {
            return None;
        }
        let a0 = raw0.max(0.);
        let a1 = raw1.min(self.life).max(0.);
        let d0 = (1. - (-self.drag * a0).exp()) / self.drag;
        let d1 = (1. - (-self.drag * a1).exp()) / self.drag;
        let x0 = self.x + self.vx0 * d0;
        let x1 = self.x + self.vx0 * d1;
        let y0 = self.y + self.vy0 * d0;
        let y1 = self.y + self.vy0 * d1;
        let u1 = (a1 / self.life).clamp(0., 1.).powf(0.85);
        let pad_x = self.curl_amp * u1 + self.radius * 1.05 + 1.5;
        let pad_y = 0.65 * self.curl_amp * u1 + self.radius * 1.05 + 1.5;
        let lift0 = -lift_scale * a0.powf(1.25);
        let lift1 = -lift_scale * a1.powf(1.25);
        Some([
            [x0.min(x1) - pad_x, x0.max(x1) + pad_x],
            [
                y0.min(y1) + lift0.min(lift1) - pad_y,
                y0.max(y1) + lift0.max(lift1) + pad_y,
            ],
        ])
    }
}

fn build_palette(colors: (u32, Option<u32>), dissolve: &Dissolve) -> Vec<[f32; 4]> {
    if !dissolve.colors.is_empty() {
        return dissolve.colors.iter().map(|&c| color_rgba(c)).collect();
    }
    let sung = color_rgba(colors.0);
    let accent = color_rgba(colors.1.unwrap_or(0xd977_5700));
    let stone = [
        (sung[0] * 0.78 + 0.04).min(1.),
        (sung[1] * 0.76 + 0.03).min(1.),
        (sung[2] * 0.72 + 0.02).min(1.),
        sung[3],
    ];
    vec![sung, accent, stone]
}

pub(super) fn arrival(segments: &[[f64; 4]], coord: f64) -> Option<f64> {
    for (i, &[t0, t1, x0, x1]) in segments.iter().enumerate() {
        if x0 == x1 {
            return Some(t0);
        }
        let p = (coord - x0) / (x1 - x0);
        if (0. ..=1.).contains(&p) {
            return Some(t0 + (t1 - t0) * p);
        }
        if i == 0 && p < 0. {
            return Some(t0);
        }
        if i + 1 == segments.len() && p > 1. {
            return Some(t1);
        }
    }
    None
}

pub(super) struct Emission<'a> {
    pub(super) spec: &'a Dissolve,
    pub(super) samples: Samples,
}

impl<'a> Emission<'a> {
    pub(super) fn new(spec: &'a Dissolve, line: &TrackLine) -> Self {
        let seed = spec.seed.wrapping_mul(0x9e37_79b9_7f4a_7c15)
            ^ (line.record as u64).wrapping_mul(0x94d0_49bb_1331_11eb)
            ^ line.display[0].to_bits();
        let count = ((line.layout.body.cells.len() as f64) * 96. * spec.density).round() as usize;
        Self {
            spec,
            samples: Samples::new(count.clamp(64, MAX_DOTS), seed),
        }
    }

    pub(super) fn draw(
        self,
        plan: &TrackLayout,
        follow: Option<&TrackLine>,
        colors: (u32, Option<u32>),
    ) -> Result<Option<Draw>, Error> {
        let Self {
            spec: dissolve,
            samples,
        } = self;
        let (candidates, mut rng) = samples.finish();
        let Some(first) = candidates.iter().map(|c| c.time).min_by(f64::total_cmp) else {
            return Ok(None);
        };

        let em_scale = plan.style.size.clamp(24., 180.) as f32 / 60.;
        let palette = build_palette(colors, dissolve);
        let spread = dissolve.spread as f32 * em_scale;
        let life_base = dissolve.lifetime as f32;
        let size_scale = dissolve.size as f32 * em_scale;
        let base_vx = dissolve.drift[0] as f32 * em_scale;
        let base_vy = dissolve.drift[1] as f32 * em_scale;

        let mut duration = 0.0f32;
        let mut dots = Vec::with_capacity(candidates.len());
        for c in candidates {
            let life = life_base * rng.uniform(0.78, 1.24);
            let t_release = (c.time - first) as f32 + rng.uniform(0., 0.4 * c.peel_duration as f32);
            duration = duration.max(t_release + life);

            let vx0 = base_vx + rng.approx_normal(26.) * spread;
            let vy0 = base_vy + rng.approx_normal(34.) * spread;
            let radius = if c.ruby {
                rng.uniform(0.85, 1.60) * size_scale
            } else {
                rng.uniform(1.15, 2.45) * size_scale
            };
            let color_slot = if palette.len() == 1 {
                0
            } else if palette.len() == 3 && dissolve.colors.is_empty() {
                let roll = rng.next_f32();
                if roll < 0.58 {
                    0
                } else if roll < 0.82 {
                    1
                } else {
                    2
                }
            } else {
                rng.index(palette.len())
            };

            dots.push(DissolveDot {
                x: c.x + rng.uniform(-0.4, 0.4),
                y: c.y + rng.uniform(-0.4, 0.4),
                vx0,
                vy0,
                drag: rng.uniform(1.05, 1.85),
                t_release,
                life,
                radius,
                curl_phase: rng.uniform(0., std::f32::consts::TAU),
                curl_amp: rng.uniform(10., 24.) * spread,
                color_idx: (color_slot * 4) as u32,
                alpha_peak: rng.uniform(0.76, 0.96),
            });
        }

        if !duration.is_finite() || duration <= 0. {
            return Err("StippleDissolve duration is outside the shader range".into());
        }
        let stop = first + f64::from(duration);
        let lift_scale = 18.0 * em_scale * if base_vy <= 0. { 1. } else { -0.35 };

        let grid = Grid::new(&dots, TIME_BINS, |dot, p| {
            dot.bounds(p.map(|t| t * duration), lift_scale)
        })?;
        let mut data = vec![duration];
        data.extend(grid.header());
        data.extend([0., 0., 0., lift_scale]);
        data.extend(dots.iter().flat_map(DissolveDot::packed));
        data[8] = data.len() as f32;
        data.extend(palette.into_iter().flatten());
        // Released particles keep their own lifetime when the lyric fades out.
        let motion = follow
            .and_then(|line| {
                Layer::transitions(
                    line.transitions
                        .line
                        .iter()
                        .filter(|rule| rule.effect != "FadeOut"),
                    [0.; 2],
                    [1.; 2],
                    0.,
                )
            })
            .map(|layer| Motion::Layers {
                layers: vec![layer],
            });
        grid.draw(Paint {
            window: [first, stop],
            transform: identity(),
            motion,
            shader: Shader::Dissolve,
            data,
            offsets: [9, 10],
            mask: dissolve.particle_shape.as_ref(),
        })
        .map(Some)
    }
}

// Whole-cell effects are independent of the highlight and paint both sides of a wipe.
#[derive(Clone, Copy)]
struct Window {
    style: usize,
    at: f64,
    duration: f64,
    ruby: bool,
}

#[derive(Default)]
pub(super) struct Schedule(std::collections::HashMap<(usize, usize), Window>);

impl Schedule {
    pub(super) fn insert(
        &mut self,
        record: usize,
        slot: usize,
        style: usize,
        at: f64,
        duration: f64,
        ruby: bool,
    ) -> Result<(), Error> {
        if !at.is_finite() || !duration.is_finite() || duration <= 0. {
            return Err("glyph dissolve needs a finite start and a positive duration".into());
        }
        if self
            .0
            .insert(
                (record, slot),
                Window {
                    style,
                    at,
                    duration,
                    ruby,
                },
            )
            .is_some()
        {
            return Err(Error::Message(format!(
                "record {record}, cell {slot}: multiple dissolves on one glyph; select a single crossing"
            )));
        }
        Ok(())
    }

    pub(super) fn emit(
        &mut self,
        plan: &TrackLayout,
        animations: &Animations,
        roles: [&Role; 2],
        fonts: &[&Font],
        colors: (u32, Option<u32>),
        (bindings, draws): (&mut Bindings, &mut Vec<Draw>),
    ) -> Result<(), Error> {
        if self.0.is_empty() {
            return Ok(());
        }
        for line in &plan.lines {
            let mut batches = std::collections::BTreeMap::new();
            let mut readings = std::collections::HashMap::<usize, Window>::new();
            for cell in &line.layout.body.cells {
                if let Some(&window) = self.0.get(&(line.record, cell.slot)) {
                    if let Some(unit) = cell.unit.filter(|_| window.ruby) {
                        // Keep a shared reading until the last selected body cell starts peeling.
                        let current = readings.entry(unit).or_insert(window);
                        if current.at < window.at {
                            *current = window;
                        }
                    }
                }
            }
            for row in &line.layout.readings {
                if let Some(&window) = readings.get(&row.unit) {
                    for cell in &row.row.cells {
                        self.0.insert((line.record, cell.slot), window);
                    }
                }
            }
            let body = line.layout.body.cells.iter().map(|c| (c, false));
            let ruby = line
                .layout
                .readings
                .iter()
                .flat_map(|r| &r.row.cells)
                .map(|c| (c, true));
            for (cell, ruby) in body.chain(ruby) {
                let Some(&Window {
                    style,
                    at,
                    duration,
                    ..
                }) = self.0.get(&(line.record, cell.slot))
                else {
                    continue;
                };
                if at < line.display[0] - 1e-8 {
                    return Err(Error::Message(format!(
                        "record {}, glyph {:?}: dissolve starts before fitted display window {:?}",
                        line.record, cell.text, line.display
                    )));
                }
                bindings.keep_until(line.record, cell.slot, at + duration);
                let role = roles[usize::from(ruby)];
                let Some(raster) = glyph_raster(role, cell, line, fonts)? else {
                    continue;
                };
                let spec = animations.dissolve(style);
                let batch = batches
                    .entry(style)
                    .or_insert_with(|| Emission::new(spec, line));
                let step = if ruby { 2.8 } else { 3.6 };
                let points = batch
                    .samples
                    .interior(&raster, step / spec.density.sqrt().clamp(0.6, 1.8));
                // Freeze the same cell transform used by the text at release. The
                // particles are then independent of later movement and row handoffs.
                let (base, mut layers) = super::cell_placement(
                    cell,
                    line,
                    &role.style,
                    line.transitions.glyph(cell.slot),
                    true,
                );
                for (onset, motion) in bindings.motions(line.record, cell.slot) {
                    if onset <= at {
                        layers.extend(motion);
                    }
                }
                let mut pose = crate::affine::Pose::from(base);
                for layer in layers {
                    pose = pose.compose(layer.freeze(at)?.base_transform());
                }
                let sweep = Sweep {
                    projection: [0.; 2],
                    local_y: false,
                    ruby,
                    display: [at, at + duration],
                    transform: pose.values(),
                    peel_duration: duration,
                };
                batch.samples.collect(&points, sweep, |_| Some(0.));
            }
            for batch in batches.into_values() {
                draws.extend(batch.draw(plan, None, colors)?);
            }
        }
        Ok(())
    }

    pub(super) fn paint(&self, animations: &Animations, draws: &mut [Draw]) -> Result<(), Error> {
        if self.0.is_empty() {
            return Ok(());
        }
        for draw in draws {
            let Some((record, slot, _)) = draw.lyric_cell else {
                continue;
            };
            let Some(window) = self.0.get(&(record, slot)) else {
                continue;
            };
            if draw.paint.is_some() {
                return Err("glyph dissolve conflicts with another glyph shader paint".into());
            }
            if draw.stop <= window.at {
                continue;
            }
            let start = window.at - draw.first;
            draw.paint = animations.dissolve(window.style).paint(
                &[[start, start, 0., 0.]],
                [0.; 2],
                false,
                [0., window.duration],
            );
        }
        Ok(())
    }
}
