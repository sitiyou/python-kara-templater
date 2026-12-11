//! Persistent stipple silhouettes on the scene timeline.
use super::{
    Draw, Error, identity,
    stipple::{Bounds, Grid, Paint, Raster, SplitMix64, TIME_BINS, color_rgba, sort_in_bands},
};
use crate::path;
use serde::Deserialize;
use std::collections::BTreeMap;

const SWAY: f32 = 1.15;

fn default_dots() -> usize {
    420
}
fn default_ambient() -> usize {
    72
}
fn default_transition() -> f64 {
    0.85
}
fn default_color() -> u32 {
    0xece7_dd00
}
fn default_bpm() -> Option<f64> {
    Some(120.)
}
fn default_breath_amp() -> f64 {
    0.018
}
fn default_fade() -> f64 {
    0.35
}

#[derive(Deserialize)]
#[serde(untagged)]
enum ShapeRef {
    Named(String),
    Icon { icon: String, size: f64 },
    Contours(Vec<path::Contour>),
}

impl ShapeRef {
    fn resolve(
        &self,
        paths: &BTreeMap<String, Vec<path::Contour>>,
        transform: [f64; 6],
    ) -> Result<Vec<path::Contour>, Error> {
        let raw = match self {
            ShapeRef::Named(name) => paths
                .get(name)
                .ok_or_else(|| Error::Message(format!("unknown stipple vignette path: {name}")))?
                .clone(),
            ShapeRef::Icon { icon, size } => path::icon::make(icon, *size, *size)?,
            ShapeRef::Contours(c) => c.clone(),
        };
        Ok(raw.into_iter().map(|c| c.placed(transform)).collect())
    }
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Motif {
    shape: ShapeRef,
    start: f64,
    end: f64,
    #[serde(default = "default_color")]
    color: u32,
    #[serde(default)]
    accent: Option<u32>,
    #[serde(default)]
    accent_shape: Option<ShapeRef>,
    #[serde(default = "default_transition")]
    transition: f64,
    #[serde(default = "identity")]
    transform: [f64; 6],
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub(in crate::portable_scene) struct StippleVignette {
    motifs: Vec<Motif>,
    #[serde(default = "identity")]
    transform: [f64; 6],
    #[serde(default = "default_dots")]
    dots: usize,
    #[serde(default = "default_ambient")]
    ambient_dots: usize,
    #[serde(default)]
    ambient_region: Option<[f64; 4]>,
    #[serde(default)]
    ambient_color: Option<u32>,
    #[serde(default = "super::one")]
    dot_size: f64,
    #[serde(default = "default_bpm")]
    breath_bpm: Option<f64>,
    #[serde(default = "default_breath_amp")]
    breath_amplitude: f64,
    #[serde(default)]
    seed: u64,
    #[serde(default = "default_fade")]
    fade_in: f64,
    #[serde(default = "default_fade")]
    fade_out: f64,
    particle_shape: Option<path::ParticleShape>,
}

#[derive(Clone, Copy)]
struct Point {
    xy: [f32; 2],
    color: usize,
}

struct Silhouette {
    points: Vec<Point>,
    center: [f32; 2],
    bounds: [f64; 4],
    palette: Vec<[f32; 4]>,
}

fn sample(
    motif: &Motif,
    paths: &BTreeMap<String, Vec<path::Contour>>,
    count: usize,
    seed: u64,
) -> Result<Silhouette, Error> {
    let shape = motif.shape.resolve(paths, motif.transform)?;
    let accent = motif
        .accent_shape
        .as_ref()
        .map(|s| s.resolve(paths, motif.transform))
        .transpose()?;
    if shape.is_empty() || accent.as_ref().is_some_and(Vec::is_empty) {
        return Err("StippleMotif shapes must contain contours".into());
    }
    let bounds = match &accent {
        Some(accent) => {
            let [x, y, w, h] = path::bounds(&shape);
            let [ax, ay, aw, ah] = path::bounds(accent);
            let [left, top] = [x.min(ax), y.min(ay)];
            [
                left,
                top,
                (x + w).max(ax + aw) - left,
                (y + h).max(ay + ah) - top,
            ]
        }
        None => path::bounds(&shape),
    };
    let [x, y, w, h] = bounds;
    if !bounds.iter().all(|v| v.is_finite()) || w <= 0. || h <= 0. {
        return Err("StippleMotif requires finite, positive shape bounds".into());
    }
    let base = Raster::new(&shape, bounds)?;
    let accent = accent.map(|a| Raster::new(&a, bounds)).transpose()?;
    let filled = || {
        base.pixels().filter_map(|(i, xy)| {
            let is_accent = accent.as_ref().is_some_and(|a| a.filled(i));
            (is_accent || base.filled(i)).then_some((xy.map(|v| v as f32), is_accent))
        })
    };
    let area = filled().count();
    if area == 0 {
        return Err("StippleMotif shape has no filled pixels".into());
    }
    let width = (area as f32 / count as f32).sqrt().max(2.);
    let mut rng = SplitMix64::new(seed);
    let mut cells = BTreeMap::new();
    // Pick a single pixel from each cell without keeping a copy of the raster.
    for pixel @ ([x, y], _) in filled() {
        let key = [(x / width).floor() as i32, (y / width).floor() as i32];
        let (seen, pick) = cells.entry(key).or_insert((0, pixel));
        *seen += 1;
        if rng.index(*seen) == 0 {
            *pick = pixel;
        }
    }
    let mut picks: Vec<_> = cells.into_values().map(|(_, p)| p).collect();
    rng.shuffle(&mut picks);
    let base_color = color_rgba(motif.color);
    let [r, g, b, a] = base_color;
    let luma = 0.299 * r + 0.587 * g + 0.114 * b;
    let mut palette = vec![
        base_color,
        [
            0.55 * r + 0.35 * luma,
            0.55 * g + 0.34 * luma,
            0.55 * b + 0.32 * luma,
            a,
        ],
    ];
    palette.extend(motif.accent.map(color_rgba));
    let mut points: Vec<_> = picks
        .into_iter()
        .cycle()
        .take(count)
        .map(|(xy, is_accent)| {
            let color = if motif.accent.is_some()
                && (is_accent || (accent.is_none() && rng.next_f32() < 0.16))
            {
                8
            } else if rng.next_f32() < 0.72 {
                0
            } else {
                4
            };
            Point {
                xy: xy.map(|v| v + rng.uniform(-0.4, 0.4)),
                color,
            }
        })
        .collect();
    sort_in_bands(&mut points, 12, |p| p.xy);
    Ok(Silhouette {
        points,
        center: [(x + 0.5 * w) as f32, (y + 0.5 * h) as f32],
        bounds,
        palette,
    })
}

struct Dot {
    radius: f32,
    phase: f32,
    alpha: f32,
    drift: [f32; 2],
    stagger: f32,
}

struct Stage<'a> {
    vignette: &'a StippleVignette,
    window: [f64; 2],
    mask: Option<&'a path::ParticleShape>,
}

impl Stage<'_> {
    fn ambient(&self, silhouettes: &[Silhouette], rng: &mut SplitMix64) -> Result<Draw, Error> {
        let [x, y, w, h] = self
            .vignette
            .ambient_region
            .unwrap_or_else(|| {
                let union = silhouettes
                    .iter()
                    .map(|s| s.bounds)
                    .reduce(|[x, y, w, h], [ax, ay, aw, ah]| {
                        let [left, top] = [x.min(ax), y.min(ay)];
                        [
                            left,
                            top,
                            (x + w).max(ax + aw) - left,
                            (y + h).max(ay + ah) - top,
                        ]
                    })
                    .unwrap();
                let [x, y, w, h] = union;
                let [px, py] = [0.45 * w.max(120.) + 60., 0.35 * h.max(90.) + 40.];
                [x - px, y - py, w + 2. * px, h + 2. * py]
            })
            .map(|v| v as f32);
        let dots: Vec<_> = (0..self.vignette.ambient_dots)
            .map(|_| {
                [
                    rng.uniform(x, x + w),
                    rng.uniform(y, y + h),
                    rng.uniform(0.9, 1.55) * self.vignette.dot_size as f32,
                    rng.uniform(0., std::f32::consts::TAU),
                    rng.uniform(9., 18.),
                    rng.uniform(6., 13.),
                ]
            })
            .collect();
        let grid = Grid::new(&dots, 1, |d, _| {
            let pad = d[2] + 1.5;
            Some([
                [d[0] - d[4] - pad, d[0] + d[4] + pad],
                [d[1] - d[5] - pad, d[1] + d[5] + pad],
            ])
        })?;
        let [first, stop] = self.window;
        let mut data = vec![
            (stop - first) as f32,
            self.vignette.fade_in as f32,
            self.vignette.fade_out as f32,
        ];
        data.extend(
            self.vignette
                .ambient_color
                .map_or([0.73, 0.71, 0.67, 0.24], color_rgba),
        );
        data.extend(grid.header());
        data.extend([0.; 2]);
        data.extend(dots.iter().flatten().copied());
        grid.draw(Paint {
            window: self.window,
            transform: self.vignette.transform,
            motion: None,
            shader: include_str!("../../shaders/stipple_ambient.glsl"),
            data,
            offsets: [14, 15],
            mask: self.mask,
        })
    }

    fn silhouettes(
        &self,
        window: [f64; 2],
        src: &Silhouette,
        dst: Option<&Silhouette>,
        dots: &[Dot],
    ) -> Result<Draw, Error> {
        let dst_center = dst.map_or(src.center, |s| s.center);
        let [x, _, w, h] = src.bounds.map(|v| v as f32);
        let flow = dst.map_or(0., |s| (h.max(s.bounds[3] as f32) / 180.).clamp(0.55, 1.45));
        let breath = 0.5 * self.vignette.breath_amplitude as f32;
        let phases: Vec<_> = dots
            .iter()
            .zip(&src.points)
            .enumerate()
            .map(|(i, (dot, a))| {
                let b = dst.map_or(a, |s| &s.points[i]);
                let delay =
                    (((a.xy[0] - x) / w).clamp(0., 1.) * 0.16 + dot.stagger).clamp(0., 0.24);
                (dot, a, b, delay)
            })
            .collect();
        let grid = Grid::new(
            &phases,
            if dst.is_some() { TIME_BINS } else { 1 },
            |(dot, a, b, delay), p| {
                let ease = |p: f32| {
                    let u = (p * 1.24 - delay).clamp(0., 1.);
                    (u * u * u * (u * (u * 6. - 15.) + 10.)).clamp(0., 1.)
                };
                let [s0, s1] = p.map(ease);
                let lift = if dst.is_some() {
                    (std::f32::consts::PI * 0.5f32.clamp(s0, s1.max(s0))).sin()
                } else {
                    0.
                };
                let bounds: Bounds = std::array::from_fn(|axis| {
                    let start = a.xy[axis];
                    let end = b.xy[axis];
                    let [p0, p1] = [s0, s1].map(|s| start + (end - start) * s);
                    let extent = (start - src.center[axis])
                        .abs()
                        .max((end - dst_center[axis]).abs());
                    let pad = extent * breath
                        + SWAY
                        + dot.radius * 1.04
                        + 1.5
                        + lift * ([48., 42.][axis] * flow + dot.drift[axis].abs());
                    [p0.min(p1) - pad, p0.max(p1) + pad]
                });
                Some(bounds)
            },
        )?;
        let [first, stop] = window;
        let mut data = vec![
            (stop - first) as f32,
            (first - self.window[0]) as f32,
            (self.window[1] - self.window[0]) as f32,
            self.vignette.fade_in as f32,
            self.vignette.fade_out as f32,
            (self.vignette.breath_bpm.unwrap_or(0.) * std::f64::consts::TAU / 60.) as f32,
            self.vignette.breath_amplitude as f32,
            SWAY,
            src.center[0],
            src.center[1],
            dst_center[0],
            dst_center[1],
            flow,
        ];
        data.extend(grid.header());
        data.extend([0., 0., 0., u8::from(dst.is_some()) as f32]);
        for (dot, a, b, delay) in phases {
            data.extend(a.xy);
            if dst.is_some() {
                data.extend(b.xy);
                data.extend(dot.drift);
                data.extend([
                    delay,
                    dot.radius,
                    dot.phase,
                    a.color as f32,
                    (src.palette.len() * 4 + b.color) as f32,
                    dot.alpha,
                ]);
            } else {
                data.extend([dot.radius, dot.phase, a.color as f32, dot.alpha]);
            }
        }
        data[22] = data.len() as f32;
        data.extend(src.palette.iter().flatten().copied());
        if let Some(dst) = dst {
            data.extend(dst.palette.iter().flatten().copied());
        }
        grid.draw(Paint {
            window,
            transform: self.vignette.transform,
            motion: None,
            shader: include_str!("../../shaders/stipple_vignette.glsl"),
            data,
            offsets: [20, 21],
            mask: self.mask,
        })
    }
}

impl StippleVignette {
    fn validate(&self) -> Result<(), Error> {
        if self.motifs.is_empty() {
            return Err("StippleVignette requires at least one motif".into());
        }
        if !(32..=900).contains(&self.dots) || self.ambient_dots > 512 {
            return Err("StippleVignette requires 32–900 dots and at most 512 ambient dots".into());
        }
        if !self.dot_size.is_finite() || self.dot_size <= 0. {
            return Err("StippleVignette dotSize must be positive and finite".into());
        }
        if [self.breath_amplitude, self.fade_in, self.fade_out]
            .iter()
            .any(|v| !v.is_finite() || *v < 0.)
        {
            return Err(
                "StippleVignette breath amplitude and fades must be non-negative and finite".into(),
            );
        }
        if self
            .breath_bpm
            .is_some_and(|bpm| !bpm.is_finite() || bpm <= 0.)
        {
            return Err("StippleVignette breathBpm must be positive and finite".into());
        }
        if self
            .ambient_region
            .is_some_and(|r| r.iter().any(|v| !v.is_finite()) || r[2] <= 0. || r[3] <= 0.)
        {
            return Err(
                "StippleVignette ambientRegion must be finite and have positive dimensions".into(),
            );
        }
        for m in &self.motifs {
            if !m.start.is_finite()
                || !m.end.is_finite()
                || m.start >= m.end
                || !m.transition.is_finite()
                || m.transition < 0.
            {
                return Err(
                    "StippleMotif requires finite start < end and a non-negative transition".into(),
                );
            }
        }
        if self
            .motifs
            .windows(2)
            .any(|pair| pair[0].end > pair[1].start)
        {
            return Err("StippleVignette motifs must be ordered and cannot overlap".into());
        }
        Ok(())
    }

    pub(super) fn draws(
        &self,
        paths: &BTreeMap<String, Vec<path::Contour>>,
    ) -> Result<Vec<Draw>, Error> {
        self.validate()?;
        let stage = Stage {
            vignette: self,
            window: [self.motifs[0].start, self.motifs.last().unwrap().end],
            mask: self.particle_shape.as_ref(),
        };
        let mut rng = SplitMix64::new(self.seed);
        let silhouettes = self
            .motifs
            .iter()
            .map(|motif| sample(motif, paths, self.dots, rng.next_u64()))
            .collect::<Result<Vec<_>, _>>()?;
        let dots: Vec<_> = (0..self.dots)
            .map(|_| {
                let angle = rng.uniform(0., std::f32::consts::TAU);
                let drift = rng.uniform(8., 22.);
                Dot {
                    radius: rng.uniform(1.25, 2.55) * self.dot_size as f32,
                    phase: rng.uniform(0., std::f32::consts::TAU),
                    alpha: rng.uniform(0.78, 0.94),
                    drift: [angle.cos() * drift, angle.sin() * drift],
                    stagger: rng.uniform(-0.08, 0.08),
                }
            })
            .collect();
        let mut draws = Vec::new();
        if self.ambient_dots > 0 {
            draws.push(stage.ambient(&silhouettes, &mut rng)?);
        }
        for (i, motif) in self.motifs.iter().enumerate() {
            let next = self.motifs.get(i + 1);
            let stop = next.map_or(motif.end, |m| m.start);
            let hold_stop = next.map_or(stop, |_| (stop - motif.transition).max(motif.start));
            let src = &silhouettes[i];
            if hold_stop > motif.start {
                draws.push(stage.silhouettes([motif.start, hold_stop], src, None, &dots)?);
            }
            if hold_stop < stop {
                draws.push(stage.silhouettes(
                    [hold_stop, stop],
                    src,
                    Some(&silhouettes[i + 1]),
                    &dots,
                )?);
            }
        }
        Ok(draws)
    }
}
