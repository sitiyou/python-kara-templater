//! Compile ordered motion channels on nested visual layers.
pub(super) mod authored;
pub(super) use authored::Program as Animation;
mod capture;
mod packed;
pub(super) use packed::unpack;
mod channels;
use channels::{BORDER, FILL, GEOMETRY, OPACITY, OUTLINE, POSITION, ROTATION, SCALE, SKEW};
pub(super) mod fold;
mod world;
use super::{Curve, Draw, Programs, Result};
use crate::timeline::seconds;
use serde::Deserialize;
use std::{collections::HashMap, rc::Rc};

fn one() -> f64 {
    1.
}
fn unit() -> [f64; 2] {
    [1., 1.]
}
fn white() -> [f64; 3] {
    [1.; 3]
}
fn hold() -> bool {
    true
}

#[derive(Clone, Deserialize, PartialEq)]
#[serde(default)]
pub(super) struct Pose {
    pub position: [f64; 2],
    pub scale: [f64; 2],
    pub skew: [f64; 2],
    pub rotation: f64,
    pub opacity: f64,
    pub border: f64,
    pub fill: [f64; 3],
    pub outline: [f64; 3],
}
impl Default for Pose {
    fn default() -> Self {
        Self {
            position: [0.; 2],
            scale: unit(),
            skew: [0.; 2],
            rotation: 0.,
            opacity: one(),
            border: 0.,
            fill: white(),
            outline: [0.; 3],
        }
    }
}
impl Pose {
    fn geometry(&self) -> [f64; 8] {
        [
            self.position[0],
            self.position[1],
            self.scale[0],
            self.scale[1],
            self.skew[0],
            self.skew[1],
            self.rotation,
            self.opacity,
        ]
    }
    fn validate(&self) -> Result<()> {
        if !(0. ..=1.).contains(&self.opacity)
            || !self
                .geometry()
                .iter()
                .chain([&self.border])
                .all(|v| (*v as f32).is_finite())
            || self.border < 0.
            || !self
                .fill
                .iter()
                .chain(&self.outline)
                .all(|v| (0. ..=1.).contains(v))
        {
            return Err("invalid motion layer pose");
        }
        Ok(())
    }
    fn write(&self, out: &mut Vec<u8>) -> Result<()> {
        self.validate()?;
        for v in self
            .position
            .into_iter()
            .chain(self.scale)
            .chain(self.skew)
            .chain([self.rotation, self.opacity, self.border])
            .chain(self.fill)
            .chain(self.outline)
        {
            out.extend((v as f32).to_le_bytes());
        }
        Ok(())
    }
    fn outer([a, b, c, d, x, y]: [f64; 6], opacity: f64) -> Self {
        let sx = a.hypot(b);
        let (sy, skew, angle) = if sx == 0. {
            (c.hypot(d), 0., (-c).atan2(d))
        } else {
            let (u, v) = (a / sx, b / sx);
            (-v * c + u * d, (u * c + v * d) / sx, b.atan2(a))
        };
        Self {
            position: [x, y],
            scale: [sx, sy],
            skew: [skew, 0.],
            rotation: angle.to_degrees(),
            opacity,
            ..Self::default()
        }
    }
}

#[derive(Clone, Deserialize)]
#[serde(rename_all = "camelCase")]
struct Call {
    effect: String,
    #[serde(default)]
    options: u32,
    #[serde(default)]
    parameters: Vec<f64>,
    #[serde(deserialize_with = "channels::read")]
    channels: u32,
    start: f64,
    duration: f64,
    #[serde(default = "hold")]
    hold: bool,
    captured: Option<Pose>,
    #[serde(default)]
    capture_base: bool,
    #[serde(default)]
    capture_at_start: bool,
    #[serde(default)]
    samples: Vec<(f64, Pose)>,
    #[serde(skip)]
    note_pulse: bool,
    #[serde(default)]
    curve: Curve,
    #[serde(default = "one")]
    progress_scale: f64,
    #[serde(default)]
    progress_offset: f64,
}
#[derive(Clone)]
pub(crate) struct Layer {
    base: Pose,
    calls: Rc<Vec<Call>>,
}

// Saved layers can share a local pose and an independently captured schedule.
#[derive(Clone, Deserialize)]
#[serde(rename_all = "camelCase")]
pub(super) struct Definition {
    base: Option<Pose>,
    base_values: Option<([f64; 9], u32, u32)>,
    base_from: Option<usize>,
    calls: Option<Rc<Vec<Call>>>,
    calls_from: Option<usize>,
    timeline: Option<authored::Timeline>,
    world: Option<world::World>,
}

// The raw schedule remains alive in the catalog while captures are resolved.
type Captures = HashMap<([u64; 15], usize), Rc<Layer>>;

impl Definition {
    fn resolve(
        self,
        layers: &[Rc<Layer>],
        schedules: &[Rc<Vec<Call>>],
        programs: &[Animation],
        captures: &mut Captures,
    ) -> Result<(Rc<Layer>, Rc<Vec<Call>>)> {
        let base = match (self.base, self.base_values) {
            (Some(_), Some(_)) => return Err("motion layer cannot set both base and baseValues"),
            (None, Some(([x, y, sx, sy, kx, ky, rotation, opacity, border], fill, outline))) => {
                if fill > 0xffffff || outline > 0xffffff {
                    return Err("motion layer colors must be 24-bit RGB");
                }
                let rgb =
                    |c: u32| [16, 8, 0].map(|shift: u32| f64::from((c >> shift) & 255) / 255.);
                Some(Pose {
                    position: [x, y],
                    scale: [sx, sy],
                    skew: [kx, ky],
                    rotation,
                    opacity,
                    border,
                    fill: rgb(fill),
                    outline: rgb(outline),
                })
            }
            (named, None) => named,
        };
        if let Some(world) = self.world {
            if base.is_some()
                || self.base_from.is_some()
                || self.calls.is_some()
                || self.timeline.is_some()
                || self.calls_from.is_some()
            {
                return Err("a world motion layer supplies its own base and calls");
            }
            let layer = world.layer(layers)?;
            let calls = layer.calls.clone();
            return Ok((Rc::new(layer), calls));
        }
        let base = match (base, self.base_from) {
            (Some(_), Some(_)) => return Err("motion layer cannot set both base and baseFrom"),
            (None, Some(i)) => layers
                .get(i)
                .ok_or("baseFrom must refer to an earlier motion layer")?
                .base
                .clone(),
            (base, None) => base.unwrap_or_default(),
        };
        let declared = match (self.timeline, self.calls) {
            (Some(_), Some(_)) => return Err("motion layer cannot set both timeline and calls"),
            (Some(timeline), None) => Some(timeline.calls(programs)?),
            (None, calls) => calls,
        };
        let raw = match (self.calls_from, declared) {
            (Some(_), Some(_)) => return Err("motion layer cannot set both calls and callsFrom"),
            (Some(i), None) => schedules
                .get(i)
                .ok_or("callsFrom must refer to an earlier motion layer")?
                .clone(),
            (None, calls) => calls.unwrap_or_default(),
        };
        let [x, y, sx, sy, kx, ky, r, a] = base.geometry();
        let [fr, fg, fb] = base.fill;
        let [or, og, ob] = base.outline;
        let pose = [
            x,
            y,
            sx,
            sy,
            kx,
            ky,
            r,
            a,
            base.border,
            fr,
            fg,
            fb,
            or,
            og,
            ob,
        ]
        .map(f64::to_bits);
        let schedule = if raw.is_empty() {
            0
        } else {
            Rc::as_ptr(&raw) as usize
        };
        let layer = match captures.entry((pose, schedule)) {
            std::collections::hash_map::Entry::Occupied(e) => e.get().clone(),
            std::collections::hash_map::Entry::Vacant(e) => {
                let calls = capture::resolve(&base, raw.clone())?;
                e.insert(Rc::new(Layer { base, calls })).clone()
            }
        };
        Ok((layer, raw))
    }
}

impl Definition {
    pub(super) fn standalone(self, programs: &[Animation]) -> Result<Layer> {
        Ok(Rc::unwrap_or_clone(
            self.resolve(&[], &[], programs, &mut Captures::new())?.0,
        ))
    }
}

pub(super) fn definitions(
    input: Vec<Definition>,
    programs: &[Animation],
) -> Result<Vec<Rc<Layer>>> {
    let mut schedules = Vec::with_capacity(input.len());
    let mut layers = Vec::with_capacity(input.len());
    let mut captures = Captures::with_capacity(input.len());
    for definition in input {
        let (layer, calls) = definition.resolve(&layers, &schedules, programs, &mut captures)?;
        layers.push(layer);
        schedules.push(calls);
    }
    Ok(layers)
}

impl Layer {
    pub(super) fn at_lyric(motion: &super::Motion, clock: [f64; 2]) -> Result<Vec<Rc<Self>>> {
        match motion.clone() {
            super::Motion::DeclaredLayers { layers } => {
                let mut resolved = definitions(layers, &[])?;
                for layer in &mut resolved {
                    for call in Rc::make_mut(&mut Rc::make_mut(layer).calls) {
                        call.start += clock[0];
                        for (time, _) in &mut call.samples {
                            *time += clock[0];
                        }
                    }
                }
                Ok(resolved)
            }
            super::Motion::Glyph {
                effect,
                start,
                duration,
                parameters,
            } => {
                let mut layers = Vec::new();
                let shader = super::Motion::Glyph {
                    effect,
                    start: Some(clock[0] + start.unwrap_or(0.)),
                    duration: Some(duration.unwrap_or(clock[1] - clock[0])),
                    parameters,
                };
                Self::append_motion(super::identity(), 1., clock, Some(shader), &mut layers)?;
                Ok(layers)
            }
            _ => Err("lyric effects require a keyframe or shader motion"),
        }
    }
    pub(super) fn phase_template(motion: &super::Motion) -> Result<Vec<Rc<Self>>> {
        let layers = Self::at_lyric(motion, [0., 1.])?;
        if layers
            .iter()
            .flat_map(|l| l.calls.iter())
            .any(|c| c.start < 0. || c.duration <= 0. || c.start + c.duration > 1. + 1e-9)
        {
            return Err("phase motion clips must lie within normalized time 0..1");
        }
        Ok(layers)
    }

    pub(super) fn place_template(template: &[Rc<Self>], start: f64, scale: f64) -> Vec<Rc<Self>> {
        template
            .iter()
            .map(|l| {
                let mut layer = (**l).clone();
                for call in Rc::make_mut(&mut layer.calls) {
                    call.start = start + call.start * scale;
                    call.duration *= scale;
                    for (time, _) in &mut call.samples {
                        *time = start + *time * scale;
                    }
                }
                Rc::new(layer)
            })
            .collect()
    }
    pub(super) fn fixed(transform: [f64; 6]) -> Rc<Self> {
        Rc::new(Self {
            base: Pose::outer(transform, 1.),
            calls: Rc::default(),
        })
    }

    pub(super) fn reflow(start: f64, duration: f64, delta: f64) -> Rc<Self> {
        Rc::new(Self {
            base: Pose::default(),
            calls: Rc::new(vec![Call {
                effect: "Tween".into(),
                parameters: vec![delta, 0.],
                channels: POSITION,
                start,
                duration,
                hold: true,
                options: 0,
                captured: None,
                capture_base: false,
                capture_at_start: false,
                samples: vec![],
                note_pulse: false,
                curve: Curve::Named(crate::timeline::Rate::EaseOut),
                progress_scale: 1.,
                progress_offset: 0.,
            }]),
        })
    }

    pub(super) fn finish(&self) -> Option<f64> {
        self.calls.iter().map(|call| call.start + call.duration).reduce(f64::max)
    }

    pub(super) fn freeze(&self, time: f64) -> Result<Rc<Self>> {
        let base = capture::at(&self.base, &self.calls, time)?;
        Ok(Rc::new(Self {
            base,
            calls: Rc::default(),
        }))
    }

    // Reserve the largest requested outline once, then evaluate the pen per frame.
    pub(super) fn tween_border(&self) -> Result<Option<f64>> {
        let mut width = None;
        for call in self.calls.iter().filter(|c| c.effect == "Tween" && c.channels & BORDER != 0) {
            let index = 2 * (call.channels & (POSITION | SCALE | SKEW)).count_ones()
                + (call.channels & (ROTATION | OPACITY)).count_ones();
            let target = *call.parameters.get(index as usize).ok_or("missing border target")?;
            if !target.is_finite() || target < 0. {
                return Err("invalid border target");
            }
            width = Some(width.unwrap_or(self.base.border).max(target));
        }
        Ok(width)
    }

    pub(super) fn writes_colors(&self) -> bool {
        self.calls
            .iter()
            .any(|c| c.channels & (FILL | OUTLINE) != 0)
    }
    pub(super) fn base_transform(&self) -> crate::affine::Pose {
        crate::affine::State::from(self.base.geometry()).matrix()
    }

    pub(super) fn layout_transform(&self) -> Option<crate::affine::Pose> {
        let moves = self.calls.iter().any(|call| {
            let spatial = call.channels & (GEOMETRY & !OPACITY);
            if spatial == 0 {
                return false;
            }
            if call.effect != "Tween" {
                return true;
            }
            // Pose keyframes also declare positions, scale and rotation for opacity-only fades.
            let values = |pose: &Pose| {
                pose.geometry()
                    .into_iter()
                    .zip([POSITION, POSITION, SCALE, SCALE, SKEW, SKEW, ROTATION])
                    .filter_map(move |(value, channel)| (spatial & channel != 0).then_some(value))
            };
            let base = values(&self.base);
            call.captured
                .as_ref()
                .is_some_and(|captured| values(captured).ne(base.clone()))
                || call
                    .parameters
                    .iter()
                    .copied()
                    .take(base.clone().count())
                    .ne(base)
        });
        (!moves).then(|| self.base_transform())
    }

    pub(super) fn static_transform(&self) -> Result<Option<(crate::affine::Pose, f64)>> {
        let p = &self.base;
        if !(0. ..=1.).contains(&p.opacity) {
            return Err("invalid group opacity");
        }
        if self
            .calls
            .iter()
            .any(|c| c.duration <= 0. || c.channels & !GEOMETRY != 0)
        {
            return Err(
                "group motion requires positive duration and transform or opacity channels",
            );
        }
        Ok(self.calls.is_empty().then(|| (self.base_transform(), p.opacity)))
    }

    pub(super) fn append_motion(
        transform: [f64; 6],
        opacity: f64,
        [first, stop]: [f64; 2],
        motion: Option<super::Motion>,
        layers: &mut Vec<Rc<Self>>,
    ) -> Result<()> {
        let outer = Pose::outer(transform, opacity);
        let mut basis = Self {
            base: outer,
            calls: Rc::default(),
        };
        let Some(motion) = motion else {
            layers.push(Rc::new(basis));
            return Ok(());
        };
        let make_call =
            |effect, parameters, start: Option<f64>, duration: Option<f64>, curve| Call {
                effect,
                parameters,
                start: start.unwrap_or(first),
                duration: duration.unwrap_or(stop - first),
                channels: GEOMETRY,
                curve,
                captured: None,
                capture_base: false,
                capture_at_start: false,
                samples: Vec::new(),
                options: 0,
                hold: true,
                note_pulse: false,
                progress_scale: 1.,
                progress_offset: 0.,
            };
        match motion {
            super::Motion::DeclaredLayers { .. } => {
                return Err("unresolved motion layer definitions")
            }
            super::Motion::Layers { layers: local } => {
                layers.push(Rc::new(basis));
                layers.extend(local);
            }
            super::Motion::Glyph {
                effect,
                parameters,
                start,
                duration,
            } => {
                let alpha = basis.base.opacity;
                basis.base.opacity = 1.;
                layers.push(Rc::new(basis));
                let call = make_call(effect, parameters, start, duration, Curve::default());
                let mut calls = Vec::new();
                if call.start > first {
                    // A single glyph shader evaluates p=0 throughout its preroll.
                    calls.push(Call {
                        start: first,
                        duration: call.start - first,
                        hold: false,
                        progress_scale: 0.,
                        ..call.clone()
                    });
                }
                calls.push(call);
                layers.push(Rc::new(Self {
                    base: Pose {
                        opacity: alpha,
                        ..Default::default()
                    },
                    calls: Rc::new(calls),
                }));
            }
            super::Motion::Tween {
                start,
                duration,
                transform: target_transform,
                opacity: target_opacity,
                curve,
                peak,
                fast_reveal,
            } => {
                let alpha = target_opacity.unwrap_or(opacity);
                if !(0. ..1.).contains(&peak) || !(0. ..=1.).contains(&alpha) {
                    return Err("invalid tween peak or opacity");
                }
                let mut params = target_transform.unwrap_or(transform).to_vec();
                params.extend([alpha, peak, f64::from(fast_reveal)]);
                Rc::make_mut(&mut basis.calls).push(make_call(
                    "AffineTween".into(),
                    params,
                    start,
                    duration,
                    curve,
                ));
                layers.push(Rc::new(basis));
            }
        }
        Ok(())
    }

    pub(super) fn cue(
        releases: &[[f64; 3]],
        flashes: &[(f64, f64, f64, bool)],
        origin: f64,
        scale: [f64; 2],
        rotation: f64,
    ) -> Option<Rc<Self>> {
        if releases.is_empty() && flashes.is_empty() {
            return None;
        }
        let mut calls = Vec::with_capacity(releases.len() + flashes.len());
        let mut add = |effect: &str,
                       parameters: Vec<f64>,
                       channels: u32,
                       start: f64,
                       duration: f64,
                       hold: bool| {
            calls.push(Call {
                effect: effect.into(),
                parameters,
                channels,
                start,
                duration,
                hold,
                options: 0,
                captured: None,
                capture_base: false,
                capture_at_start: false,
                samples: vec![],
                note_pulse: false,
                curve: Curve::default(),
                progress_scale: 1.,
                progress_offset: 0.,
            });
        };
        for &[time, x, y] in releases {
            add(
                "Translation",
                vec![0., 0., -x, -y, 1., 1., 0., 1.],
                POSITION,
                time,
                0.01,
                true,
            );
        }
        for &(time, duration, alpha, hold) in flashes {
            if hold {
                add("Tween", vec![alpha], OPACITY, origin + time, duration, true);
            } else {
                add(
                    "Translation",
                    vec![0.; 8],
                    OPACITY,
                    origin + time,
                    duration,
                    false,
                );
            }
        }
        Some(Rc::new(Self {
            base: Pose {
                scale,
                rotation,
                ..Default::default()
            },
            calls: Rc::new(calls),
        }))
    }

    pub(super) fn lamp_exit(end: f64, [duration, dx, dy]: [f64; 3]) -> Rc<Self> {
        let (effect, channels, parameters) = if dx == 0. && dy == 0. {
            ("FadeOut", OPACITY, vec![])
        } else {
            ("Tween", POSITION | OPACITY, vec![dx, dy, 0.])
        };
        Rc::new(Self {
            base: Pose::default(),
            calls: Rc::new(vec![Call {
                effect: effect.into(),
                channels,
                parameters,
                start: end - duration,
                duration,
                hold: true,
                options: 0,
                captured: None,
                capture_base: false,
                capture_at_start: false,
                samples: vec![],
                note_pulse: false,
                curve: Curve::default(),
                progress_scale: 1.,
                progress_offset: 0.,
            }]),
        })
    }

    pub(super) fn glyph_pose(
        rules: &[crate::transitions::preset::Playback],
        position: [f64; 2],
        scale: [f64; 2],
        rotation: f64,
    ) -> Rc<Self> {
        Self::transitions(rules.iter(), position, scale, rotation).unwrap_or_else(|| {
            Rc::new(Self {
                base: Pose {
                    position,
                    scale,
                    rotation,
                    ..Pose::default()
                },
                calls: Rc::default(),
            })
        })
    }

    pub(super) fn transitions<'a>(
        rules: impl Iterator<Item = &'a crate::transitions::preset::Playback>,
        position: [f64; 2],
        scale: [f64; 2],
        rotation: f64,
    ) -> Option<Rc<Self>> {
        let calls: Vec<_> = rules
            .map(|r| {
                let (effect, parameters, channels) = match r.effect {
                    "hide" => ("Translation", vec![0.; 8], OPACITY),
                    "char_drip" => (r.effect, r.parameters.clone(), POSITION | SKEW | OPACITY),
                    "ZoomPulse" => ("Transform", r.parameters.clone(), POSITION | SCALE),
                    "ScalePulse" => (r.effect, r.parameters.clone(), POSITION | SCALE),
                    "stroke_flash" => (r.effect, r.parameters.clone(), OPACITY | BORDER),
                    "stretch_halo" => (
                        r.effect,
                        r.parameters.clone(),
                        POSITION | SCALE | OPACITY | BORDER,
                    ),
                    "glow" | "glow_echo" | "stretch" => {
                        (r.effect, r.parameters.clone(), POSITION | SCALE | OPACITY)
                    }
                    "Slide" => (r.effect, r.parameters.clone(), POSITION | OPACITY),
                    "FadeIn" | "FadeOut" => (r.effect, Vec::new(), OPACITY),
                    "assemble_in" | "dissolve_out" => (r.effect, r.parameters.clone(), OPACITY),
                    _ => (r.effect, r.parameters.clone(), GEOMETRY),
                };
                Call {
                    effect: effect.into(),
                    parameters,
                    channels,
                    start: r.start,
                    duration: r.duration,
                    hold: !matches!(r.effect, "hide" | "ScalePulse" | "ZoomPulse"),
                    options: if r.effect == "ZoomPulse" { 3 } else { 0 },
                    captured: None,
                    capture_base: false,
                    capture_at_start: false,
                    samples: Vec::new(),
                    note_pulse: r.effect == "ScalePulse",
                    curve: Curve::Named(r.rate),
                    progress_scale: r.progress[1],
                    progress_offset: r.progress[0],
                }
            })
            .collect();
        (!calls.is_empty()).then(|| {
            Rc::new(Self {
                base: Pose {
                    position,
                    scale,
                    rotation,
                    ..Pose::default()
                },
                calls: Rc::new(calls),
            })
        })
    }
}
impl Call {
    fn active_at(&self, time: f64) -> bool {
        seconds(time - self.start) >= 0.
            && (self.hold || time < seconds(self.start + self.duration))
    }

    fn has_unit_progress(&self) -> bool {
        // The renderer interpolates with encoded f32 values. Splitting a note
        // at a rounded clock boundary can make its f64 duration ratio > 1.
        let start = self.progress_offset as f32;
        let scale = self.progress_scale as f32;
        start >= 0. && scale >= 0. && start + scale <= 1.
    }

    fn validate_capture(&self) -> Result<()> {
        if self.duration <= 0. {
            return Err("motion duration must be positive");
        }
        if let Some(p) = &self.captured {
            p.validate()?;
        }
        if self.capture_base && (self.captured.is_some() || !self.samples.is_empty()) {
            return Err("captureBase cannot be combined with an explicit capture");
        }
        if (self.effect == "SamplePose") == self.samples.is_empty()
            || !self.samples.is_empty() && (self.captured.is_some() || !self.parameters.is_empty())
        {
            return Err("SamplePose requires timed poses and no separate capture or parameters");
        }
        for (i, (t, p)) in self.samples.iter().enumerate() {
            if i > 0 && *t <= self.samples[i - 1].0 {
                return Err("sample times must increase");
            }
            p.validate()?;
        }
        Ok(())
    }

    fn has_capture(&self) -> bool {
        self.capture_base || self.captured.is_some() || !self.samples.is_empty()
    }

    fn capture_at<'a>(&'a self, time: f64, base: &'a Pose) -> Option<&'a Pose> {
        if self.capture_base {
            return Some(base);
        }
        if self.samples.is_empty() {
            return self.captured.as_ref();
        }
        let n = self.samples.partition_point(|(t, _)| seconds(*t) <= time);
        Some(&self.samples[n.saturating_sub(1)].1)
    }

    fn write(
        &self,
        programs: &mut Programs,
        time: f64,
        base: &Pose,
        out: &mut Vec<u8>,
    ) -> std::result::Result<(), super::Error> {
        let channels = self.channels;
        let opts = if self.effect == "Tween" {
            channels
        } else {
            self.options
        };
        let expected = match self.effect.as_str() {
            "FadeIn" | "FadeOut" | "SamplePose" => 0,
            "Jump" | "stroke_flash" => 2,
            "ScalePulse" | "Slide" => 4,
            "DriftOut" => 6,
            "CurveIn" | "Translation" => 8,
            "Transform" => {
                if opts & 2 == 0 {
                    8
                } else {
                    11
                }
            }
            "AffineTween" => 9,
            "Tween" => [2, 2, 2, 1, 1, 1, 3, 3]
                .iter()
                .enumerate()
                .filter(|(i, _)| channels & (1 << i) != 0)
                .map(|(_, n)| *n)
                .sum(),
            other => match programs.modules.get(other) {
                Some(super::MotionProgram::Wgsl { arity, .. }) => *arity,
                Some(super::MotionProgram::Glsl { .. }) => self.parameters.len(),
                None => super::glyph_args(other)?,
            },
        };
        if self.parameters.len() != expected
            || self.parameters.iter().any(|&v| !(v as f32).is_finite())
        {
            return Err("invalid layer motion parameters".into());
        }
        let id = programs.id(&self.effect, opts)?;
        let captured = self.capture_at(time, base);
        for n in [id, channels, u32::from(captured.is_some()), expected as u32] {
            out.extend(n.to_le_bytes());
        }
        for v in [
            self.start,
            self.duration,
            self.progress_scale,
            self.progress_offset,
        ] {
            out.extend(v.to_le_bytes());
        }
        for &v in &self.parameters {
            out.extend((v as f32).to_le_bytes());
        }
        if let Some(p) = captured {
            p.write(out)?;
        }
        self.curve.write(out)?;
        Ok(())
    }
}

// Bound nested tween layers from the inside out, then apply the catalog
// envelope to any remaining outer motion.
pub(super) fn envelope(
    layers: &[Rc<Layer>],
    draw: &Draw,
    time: f64,
    programs: &mut Programs<'_>,
) -> std::result::Result<Vec<u8>, super::Error> {
    let [a, b, c, d, _, _] = draw.transform;
    let mut offsets = [0.; 4];
    let mut prefix = 0;
    for layer in layers {
        let [call] = layer.calls.as_slice() else {
            break;
        };
        let [dx, dy] = call.parameters.as_slice() else {
            break;
        };
        if layer.base != Pose::default()
            || call.effect != "Tween"
            || call.channels != POSITION
            || call.has_capture()
            || !call.has_unit_progress()
            || !matches!(call.curve, Curve::Named(_))
        {
            break;
        }
        let x = a * dx + c * dy;
        let y = b * dx + d * dy;
        offsets[0] += x.min(0.);
        offsets[1] += y.min(0.);
        offsets[2] += x.max(0.);
        offsets[3] += y.max(0.);
        prefix += 1;
    }
    let layers = &layers[prefix..];
    let bounds = layers
        .iter()
        .rev()
        .map_while(|layer| keyframe_bounds(layer, time))
        .collect::<Vec<_>>();
    let outer = layer_envelope(&layers[..layers.len() - bounds.len()], draw, time, programs)?;
    let envelope = if outer.is_empty() || bounds.is_empty() {
        outer
    } else {
        // Each authored keyframe layer moves in its parent's coordinates.
        crate::coverage::keyframes(&outer, &bounds)
    };
    // The outermost position tweens move the entire inner envelope in canvas space.
    Ok(if prefix > 0 && !envelope.is_empty() {
        crate::coverage::translated(&envelope, offsets)
    } else {
        envelope
    })
}

fn keyframe_bounds(layer: &Layer, time: f64) -> Option<crate::coverage::KeyframeBounds> {
    use crate::coverage::KeyframeBounds;
    // Track each channel independently. An uncaptured tween can read the
    // result of earlier calls, while a capture replaces only the written axes.
    let mut lo = layer.base.geometry();
    let mut hi = lo;
    for call in layer.calls.iter().filter(|call| call.active_at(time)) {
        // A fade or paint change on an inner layer cannot move the mask.
        // Keep bounding the parent tweens instead of covering the whole canvas.
        if call.channels & (POSITION | SCALE | SKEW | ROTATION) == 0 {
            continue;
        }
        // A slide adds a fraction of its offset in the layer's local space.
        // Preserve the incoming range when a parent or child is also moving.
        if call.effect == "Slide"
            && call.channels & (POSITION | SCALE | SKEW | ROTATION) == POSITION
            && !call.has_capture()
            && call.has_unit_progress()
            && matches!(call.curve, Curve::Named(_))
        {
            let &[dx, dy, ..] = call.parameters.as_slice() else { return None };
            for (i, delta) in [dx, dy].into_iter().enumerate() {
                lo[i] += delta.min(0.);
                hi[i] += delta.max(0.);
            }
            continue;
        }
        if call.effect != "Tween"
            || !call.has_unit_progress()
            || matches!(&call.curve, Curve::Knots(knots) if knots.iter().any(|[_, y]| !(0. ..=1.).contains(y)))
        {
            return None;
        }
        let at_target = time >= seconds(call.start + call.duration)
            && call.progress_offset as f32 + call.progress_scale as f32 == 1.
            && !matches!(call.curve, Curve::Named(super::Rate::Jump) | Curve::Knots(_));
        let captured = call.capture_at(time, &layer.base).map(Pose::geometry);
        let mut values = call.parameters.iter();
        for (i, channel) in [POSITION, POSITION, SCALE, SCALE, SKEW, SKEW, ROTATION]
            .into_iter()
            .enumerate()
        {
            if call.channels & channel == 0 {
                continue;
            }
            let target = *values.next()?;
            if at_target {
                lo[i] = target;
                hi[i] = target;
            } else {
                lo[i] = target.min(captured.map_or(lo[i], |pose| pose[i]));
                hi[i] = target.max(captured.map_or(hi[i], |pose| pose[i]));
            }
        }
    }
    Some(KeyframeBounds::from_range(lo, hi))
}

fn layer_envelope(
    layers: &[Rc<Layer>],
    draw: &Draw,
    time: f64,
    programs: &mut Programs<'_>,
) -> std::result::Result<Vec<u8>, super::Error> {
    use crate::affine::{Pose as Matrix, State};
    let mut outer = Matrix::from(draw.transform);
    let mut inner = Matrix::from(super::identity());
    let mut motion = None;
    for layer in layers {
        let mut base = layer.base.geometry();
        let mut active = None;
        for call in layer.calls.iter() {
            let mask = call.channels & 15;
            if seconds(time - call.start) < 0. || mask == 0 {
                continue;
            }
            if !call.has_capture()
                && matches!(
                    call.effect.as_str(),
                    "transition_fade" | "assemble_in" | "dissolve_out"
                )
            {
                continue;
            }
            let done = time >= seconds(call.start + call.duration);
            if done && !call.hold {
                continue;
            }
            if !call.has_unit_progress() {
                return Ok(Vec::new());
            }
            let endpoint = done
                && call.progress_offset + call.progress_scale == 1.
                && !matches!(call.curve, Curve::Named(super::Rate::Jump));
            // An uncaptured entrance returns its incoming geometry at the endpoint,
            // even when an earlier call on the same layer is still in flight.
            if endpoint
                && !call.has_capture()
                && (matches!(call.effect.as_str(), "tilt_pop" | "utopia_in")
                    || matches!(
                        call.effect.as_str(),
                        "spin_flip" | "char_drip" | "glow" | "stretch" | "Slide"
                    ) && call.parameters.get(2).is_some_and(|v| *v != 0.))
            {
                continue;
            }
            let captured = call
                .capture_at(time, &layer.base)
                .map_or(base, Pose::geometry);
            if active.is_some() {
                if mask != 15 || !call.has_capture() {
                    return Ok(Vec::new());
                }
                active = None;
            }
            if call.effect == "Translation" && mask == POSITION && call.parameters.len() == 8 {
                base[0] = captured[0] + call.parameters[2];
                base[1] = captured[1] + call.parameters[3];
                continue;
            }
            // A held glyph pose is fixed over this entire window. Later captures can
            // overwrite only some of its channels before the next moving effect.
            if endpoint && layer.calls.iter().any(Call::has_capture) {
                if let Some(pose) = crate::affine::glyph::sample(
                    &call.effect,
                    State::from(captured),
                    1.,
                    &call.parameters,
                ) {
                    for (i, bit) in [1, 1, 2, 2, 4, 4, 8].into_iter().enumerate() {
                        if mask & bit != 0 {
                            base[i] = pose.values()[i];
                        }
                    }
                    continue;
                }
            }
            let particle = crate::particles::arity(&call.effect).is_some();
            let particle_channels = if matches!(
                call.effect.as_str(),
                "particle_ring" | "particle_note" | "particle_twinkle"
            ) {
                3
            } else {
                11
            };
            let bounded_particle =
                particle && mask & particle_channels == particle_channels && base == captured;
            let bounded_slide = call.effect == "Slide"
                && mask == 1
                && base == captured
                && call.parameters.len() == 4
                && matches!(call.curve, Curve::Named(_));
            let bounded_shear = call.effect == "char_drip" && mask == 5 && base == captured;
            let bounded_zoom = call.effect == "Transform"
                && call.options == 3
                && mask == 3
                && base[4..7] == captured[4..7]
                && matches!(
                    call.parameters.as_slice(),
                    [_, _, 0., 0., 1., 1., 0., 1., note, duration, exponent]
                        if *note > 0. && *duration > 0. && *exponent > 0.
                );
            if !bounded_slide
                && !bounded_shear
                && !bounded_particle
                && !bounded_zoom
                && ((mask != 15
                    && !(matches!(
                        call.effect.as_str(),
                        "ScalePulse" | "glow" | "glow_echo" | "stretch" | "stretch_halo"
                    ) && mask == 3
                        && base[4..7] == captured[4..7]))
                    || !matches!(
                        call.effect.as_str(),
                        "utopia_in"
                            | "utopia_out"
                            | "scatter_out"
                            | "converge_out"
                            | "tilt_pop"
                            | "spin_flip"
                            | "glow"
                            | "glow_echo"
                            | "stretch"
                            | "stretch_halo"
                            | "ScalePulse"
                    ))
            {
                return Ok(Vec::new());
            }
            active = Some((call, captured));
        }
        if let Some(active) = active {
            if motion.replace(active).is_some() {
                return Ok(Vec::new());
            }
        } else {
            let m = State::from(base).matrix();
            if motion.is_some() {
                inner = inner.compose(m);
            } else {
                outer = outer.compose(m);
            }
        }
    }
    if let Some((call, base)) = motion {
        if call.effect == "Transform" && call.options == 3 {
            let state = State::from(base);
            let [px, py] = [call.parameters[0], call.parameters[1]];
            let mut result = 1u32.to_le_bytes().to_vec();
            result.extend(2u32.to_le_bytes());
            for scale in [1., 1.1] {
                let pose = state.local([0., 0., scale, scale, 0., 1., px, py]).matrix();
                for value in outer.compose(pose).compose(inner).values() {
                    result.extend(value.to_le_bytes());
                }
            }
            // The projected corner coordinates are affine in the uniform zoom factor.
            result.extend(1f64.to_le_bytes());
            return Ok(result);
        }
        if call.effect == "Slide" {
            let local = State::from(base).matrix();
            let shifted = Matrix {
                x: local.x + call.parameters[0],
                y: local.y + call.parameters[1],
                ..local
            };
            let mut result = 1u32.to_le_bytes().to_vec();
            result.extend(2u32.to_le_bytes());
            for pose in [local, shifted] {
                for value in outer.compose(pose).compose(inner).values() {
                    result.extend(value.to_le_bytes());
                }
            }
            result.extend(1f64.to_le_bytes());
            return Ok(result);
        }
        return super::glyph_envelope(
            &call.effect,
            &call.parameters,
            base,
            outer.values(),
            inner.values(),
            programs,
        );
    }
    let mut out = 1u32.to_le_bytes().repeat(2);
    for v in outer.values().into_iter().chain([0.]) {
        out.extend(v.to_le_bytes());
    }
    Ok(out)
}

// A complete isolated note is affine on either side of its attack peak.
// Interpolating its two world-space matrices also avoids per-frame composition.
pub(super) fn note_tween(
    layers: &[Rc<Layer>],
    draw: &Draw,
    time: f64,
) -> Option<([f64; 6], super::Motion)> {
    use crate::affine::{Pose as Matrix, State};
    let mut base = Matrix::from(draw.transform);
    let mut peak = base;
    let mut active = None;
    for layer in layers {
        let b = &layer.base;
        if b.opacity != 1. {
            return None;
        }
        let local = State::from([
            b.position[0],
            b.position[1],
            b.scale[0],
            b.scale[1],
            b.skew[0],
            b.skew[1],
            b.rotation,
            b.opacity,
        ])
        .matrix();
        base = base.compose(local);
        peak = peak.compose(local);
        for call in layer.calls.iter() {
            if seconds(time - call.start) < 0. {
                continue;
            }
            if time >= seconds(call.start + call.duration) {
                // The catalog entrances are identities at their held endpoints.
                if !call.hold
                    || !call.has_capture()
                        && call.progress_offset + call.progress_scale == 1.
                        && !matches!(call.curve, Curve::Named(super::Rate::Jump))
                        && (matches!(call.effect.as_str(), "utopia_in" | "tilt_pop" | "FadeIn")
                            || matches!(
                                call.effect.as_str(),
                                "spin_flip" | "char_drip" | "glow" | "stretch" | "Slide"
                            ) && call.parameters.get(2).is_some_and(|v| *v != 0.))
                {
                    continue;
                }
            }
            if !call.note_pulse
                || active.is_some()
                || call.progress_offset != 0.
                || call.progress_scale != 1.
            {
                return None;
            }
            let &[px, py, size, _] = call.parameters.as_slice() else {
                return None;
            };
            peak = peak.compose(Matrix::from([
                size,
                0.,
                0.,
                size,
                px - size * px,
                py - size * py,
            ]));
            active = Some(call);
        }
    }
    let call = active?;
    Some((
        base.values(),
        super::Motion::Tween {
            start: Some(call.start),
            duration: Some(call.duration),
            transform: Some(peak.values()),
            opacity: Some(draw.opacity),
            curve: call.curve.clone(),
            peak: call.parameters[3],
            fast_reveal: false,
        },
    ))
}

pub(super) fn contains_note(layers: &[Rc<Layer>]) -> bool {
    layers.iter().any(|l| l.calls.iter().any(|c| c.note_pulse))
}

pub(super) fn changes_pen_metric(layers: &[Rc<Layer>]) -> bool {
    layers.iter().any(|layer| {
        layer.base.scale != unit()
            || layer.base.skew != [0.; 2]
            || layer.base.rotation != 0.
            || layer
                .calls
                .iter()
                .any(|call| call.channels & (SCALE | SKEW | channels::ROTATION) != 0)
    })
}

pub(super) fn changes_opacity(layers: &[Rc<Layer>]) -> bool {
    layers.iter().any(|layer| {
        layer.base.opacity != 1. || layer.calls.iter().any(|call| call.channels & OPACITY != 0)
    })
}

pub(super) fn windows(layers: &[Rc<Layer>], visible: &[[f64; 2]]) -> Result<Vec<[f64; 2]>> {
    if layers.is_empty() {
        return Err("empty motion layers");
    }
    let mut boundaries = Vec::new();
    for layer in layers {
        layer.base.validate()?;
        for call in layer.calls.iter() {
            call.validate_capture()?;
            boundaries.extend(call.samples.iter().map(|(t, _)| seconds(*t)));
            boundaries.extend([seconds(call.start), seconds(call.start + call.duration)]);
        }
    }
    boundaries.sort_unstable_by(f64::total_cmp);
    boundaries.dedup();
    let mut result = Vec::new();
    for &[lo, hi] in visible {
        let first = boundaries.partition_point(|t| *t <= lo);
        let stop = boundaries.partition_point(|t| *t < hi);
        let mut prev = lo;
        for &t in &boundaries[first..stop] {
            result.push([prev, t]);
            prev = t;
        }
        result.push([prev, hi]);
    }
    Ok(result)
}

pub(super) fn encode(
    layers: &[Rc<Layer>],
    draw: &Draw,
    time: f64,
    programs: &mut Programs,
) -> std::result::Result<Vec<u8>, super::Error> {
    let outer = draw.transform != super::identity() || draw.opacity != 1.;
    let mut out = 3u32.to_le_bytes().to_vec();
    out.extend(((layers.len() + usize::from(outer)) as u32).to_le_bytes());
    if outer {
        Pose::outer(draw.transform, draw.opacity).write(&mut out)?;
        out.extend(0u32.to_le_bytes());
    }
    for layer in layers {
        layer.base.write(&mut out)?;
        let position = out.len();
        out.extend(0u32.to_le_bytes());
        let mut count = 0u32;
        let mut written = 0;
        for call in layer.calls.iter().filter(|call| call.active_at(time)) {
            // A capture reads its own pose. If it replaces every earlier
            // write, discard the already validated calls for this layer.
            if call.has_capture() && written & !call.channels == 0 {
                out.truncate(position + 4);
                count = 0;
            }
            written |= call.channels;
            call.write(programs, time, &layer.base, &mut out)?;
            count += 1;
        }
        out[position..position + 4].copy_from_slice(&count.to_le_bytes());
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn partial_tweens_bound_captured_and_inherited_channels() {
        use crate::coverage::KeyframeBounds;

        let calls = serde_json::from_str(r#"[
            {"effect":"Tween","start":0,"duration":1,"channels":["position","scale"],
             "parameters":[60,30,-2,1]},
            {"effect":"Tween","start":0,"duration":1,"channels":["skew","rotation"],
             "captured":{"position":[500,500],"skew":[0,-0.5]},
             "parameters":[0.25,0,90]},
            {"effect":"Tween","start":0,"duration":1,"channels":["position"],
             "parameters":[40,-5]},
            {"effect":"FadeOut","start":0,"duration":1,"channels":["opacity"],"parameters":[]}
        ]"#).unwrap();
        let layer = Layer { base: Pose::default(), calls: Rc::new(calls) };
        let Some(KeyframeBounds::Moving { centers, scale }) = keyframe_bounds(&layer, 0.5) else {
            panic!("expected a bounded tween");
        };
        assert_eq!(centers, [0., -5., 60., 30.]);
        assert_eq!(scale, 3.);
        let Some(KeyframeBounds::Fixed(pose)) = keyframe_bounds(&layer, 1.) else {
            panic!("expected the held endpoint");
        };
        let expected = crate::affine::State::from([40., -5., -2., 1., 0.25, 0., 90., 1.]);
        assert_eq!(pose.values(), expected.matrix().values());
    }

    #[test]
    fn slide_preserves_an_earlier_tweens_range() {
        let calls = serde_json::from_str(r#"[
            {"effect":"Tween","start":0,"duration":1,"channels":["position"],
             "parameters":[60,30]},
            {"effect":"Slide","start":0,"duration":1,"channels":["position","opacity"],
             "parameters":[-12,5,1,0]}
        ]"#).unwrap();
        let layer = Layer { base: Pose::default(), calls: Rc::new(calls) };
        let Some(crate::coverage::KeyframeBounds::Shift { pose, travel }) = keyframe_bounds(&layer, 0.5) else {
            panic!("expected a bounded slide");
        };
        assert_eq!([pose.x, pose.y], [-12., 0.]);
        assert_eq!(travel, [72., 35.]);
    }

    #[test]
    fn captures_replace_only_fully_overwritten_history() {
        let draw = serde_json::from_str(r#"{"first":0,"stop":1}"#).unwrap();
        let modules = Default::default();
        let mut programs = Programs {
            modules: &modules,
            functions: vec![],
            cases: vec![],
            ids: HashMap::new(),
            offsets: HashMap::new(),
        };
        let mut encode_calls = |calls| {
            let layer = Rc::new(Layer { base: Pose::default(), calls: Rc::new(calls) });
            encode(&[layer], &draw, 0.5, &mut programs).unwrap()
        };
        let first = Layer::reflow(0., 1., 30.).calls[0].clone();
        let mut next = Layer::reflow(0., 1., 60.).calls[0].clone();
        assert_ne!(encode_calls(vec![first.clone(), next.clone()]), encode_calls(vec![next.clone()]));
        next.capture_base = true;
        assert_eq!(encode_calls(vec![first.clone(), next.clone()]), encode_calls(vec![next.clone()]));
        next.channels = SCALE;
        assert_ne!(encode_calls(vec![first, next.clone()]), encode_calls(vec![next]));
    }

    #[test]
    fn reflow_bounds_cover_both_directions_in_canvas_space() {
        let draw = serde_json::from_str(
            r#"{"first": 0, "stop": 1, "transform": [0, 1, -1, 0, 300, 240]}"#,
        )
        .unwrap();
        let modules = Default::default();
        let mut programs = Programs {
            modules: &modules,
            functions: vec![],
            cases: vec![],
            ids: HashMap::new(),
            offsets: HashMap::new(),
        };
        let layers = [Layer::reflow(0., 1., -130.), Layer::reflow(0., 1., 64.)];
        let mut coverage: Vec<_> = [10u32, 10, 64].into_iter().flat_map(u32::to_le_bytes).collect();
        coverage.extend(envelope(&layers, &draw, 0.5, &mut programs).unwrap());
        coverage.extend(0u32.to_le_bytes());
        coverage.extend([0.0f64, 0., 20., 10., 0.].into_iter().flat_map(f64::to_le_bytes));
        let mut tiles = Vec::new();
        crate::coverage::rectangles_into(&coverage, &mut tiles).unwrap();
        let words: Vec<_> = tiles
            .chunks_exact(4)
            .map(|n| u32::from_le_bytes(n.try_into().unwrap()))
            .collect();
        assert_eq!(words, [10, 10, 0, 4, 1, 5, 6]);
    }
}
