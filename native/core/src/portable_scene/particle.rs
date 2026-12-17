//! Place a single seeded karaoke ornament in the scene's painter order.
use super::{identity, layers::Layer, shapes::Source, white, Draw, Motion, Shape};
use crate::{
    particles::{stars::Burst, Plan, Request},
    timeline::Rate,
    transitions::preset::Playback,
};
use serde::Deserialize;

#[derive(Deserialize)]
pub(super) struct Emission {
    #[serde(flatten)]
    request: Request,
    #[serde(default)]
    birth: f64,
    #[serde(default)]
    position: [f64; 2],
    #[serde(default = "white")]
    color: u32,
}

impl Emission {
    pub(super) fn draw(self) -> super::Result<Option<Draw>> {
        if self.birth < 0. {
            return Err("particle birth cannot be negative");
        }
        Ok(self
            .request
            .plan()?
            .and_then(|p| emission(self.birth, self.position, self.color, p, None)))
    }
}

#[derive(Deserialize)]
pub(super) struct StarBurst {
    #[serde(flatten)]
    burst: Burst,
    #[serde(default)]
    birth: f64,
    #[serde(default)]
    position: [f64; 2],
    #[serde(default = "palette")]
    colors: Vec<u32>,
}
fn palette() -> Vec<u32> {
    vec![white()]
}
impl StarBurst {
    pub(super) fn draws(self) -> super::Result<impl Iterator<Item = Draw>> {
        if self.birth < 0. {
            return Err("particle birth cannot be negative");
        }
        let stars = self.burst.stars(self.colors.len())?;
        Ok(stars.into_iter().filter_map(move |s| {
            emission(
                self.birth,
                self.position,
                self.colors[s.variant],
                s.plan,
                None,
            )
        }))
    }
}

pub(super) fn emission(
    birth: f64,
    position: [f64; 2],
    color: u32,
    plan: Plan,
    display: Option<[f64; 2]>,
) -> Option<Draw> {
    let onset = birth + plan.delay;
    let end = onset + plan.duration;
    let [first, stop] = display.map_or([onset, end], |[a, b]| [onset.max(a), end.min(b)]);
    if first >= stop {
        return None;
    }
    let duration = stop - first;
    let progress = if display.is_some() {
        [(first - onset) / plan.duration, duration / plan.duration]
    } else {
        [0., 1.]
    };
    let rule = Playback {
        effect: plan.effect,
        start: first,
        duration,
        progress,
        parameters: plan.parameters,
        rate: Rate::Linear,
        pivot: None,
    };
    let origin = [position[0] + plan.offset[0], position[1] + plan.offset[1]];
    let layers = Layer::transitions(
        std::iter::once(&rule),
        origin,
        [1. / plan.raster_size; 2],
        plan.rotation,
    )
    .into_iter()
    .collect();
    Some(Draw {
        _nested: (),
        animated_border: false,
        lyric_cell: None,
        wipe_waiting: false,
        fragment_clip: None,
        ancestry: Default::default(),
        clock_start: None,
        layer_refs: None,
        layer_stack: None,
        material_refs: None,
        clip_ref: None,
        shape_ref: None,
        band: None,
        sweep: None,
        paint: None,
        first,
        stop,
        transform: identity(),
        opacity: 1.,
        clip: None,
        gradient: None,
        motion: Some(Motion::Layers { layers }),
        materials: Vec::new(),
        planes: Vec::new(),
        shape: Some(
            Shape {
                source: Source::Sprite {
                    sprite: plan.sprite.into(),
                    size: plan.raster_size,
                },
                paint: super::shapes::Appearance {
                    variable_blur: None,
                    side: None,
                    face_opacity: None,
                    filled: true,
                    solid_backing: false,
                    color,
                    border: 0.,
                    scale_border: false,
                    outline_color: color,
                    blur: 0.,
                    shadow: [0.; 2],
                    shadow_color: 0,
                }
                .into(),
            }
            .into(),
        ),
    })
}
