//! Apply nested scene clocks, placements and screen clips to a drawable leaf.
use super::{
    layers::{self, Animation, Definition, Layer},
    Draw, Motion, Result,
};
use crate::{affine::Pose, clips::Clip};
use serde::Deserialize;
use std::rc::Rc;

#[derive(Deserialize)]
pub(super) struct Group {
    #[serde(rename = "clockStart")]
    clock_start: Option<f64>,
    first: Option<f64>,
    stop: Option<f64>,
    clip: Option<Clip>,
    motion: Option<Motion>,
    #[serde(flatten)]
    layer: Definition,
    #[serde(skip)]
    placement: Option<Rc<Layer>>,
    pub anchor: Option<super::track::anchor::Anchor>,
    pub draws: Vec<super::composition::Input>,
}

#[derive(Clone, Default)]
pub(super) struct Ancestry {
    pub visible: Option<[f64; 2]>,
    pub clips: Vec<Rc<[u8]>>,
}

#[derive(Clone, Copy)]
pub(super) struct LayoutFrame {
    pub pose: Option<Pose>,
    pub anchored: bool,
    pub visible: [f64; 2],
}

impl Default for LayoutFrame {
    fn default() -> Self {
        Self {
            pose: Some(super::identity().into()),
            anchored: false,
            visible: [0., f64::INFINITY],
        }
    }
}

impl Group {
    pub(super) fn attach(self, draws: &mut [Draw], animations: &[Animation]) -> Result<()> {
        let placement = match self.placement {
            Some(placement) => placement,
            None => Rc::new(self.layer.standalone(animations)?),
        };
        let motion = match self.motion {
            None => Vec::new(),
            Some(Motion::DeclaredLayers { layers }) => layers::definitions(layers, animations)?,
            Some(Motion::Layers { layers }) => layers,
            Some(motion) => {
                let first = self.first.unwrap_or(0.);
                let stop = self
                    .stop
                    .unwrap_or_else(|| draws.iter().map(|d| d.stop).fold(first, f64::max));
                let mut layers = Vec::new();
                Layer::append_motion(
                    super::identity(),
                    1.,
                    [first, stop],
                    Some(motion),
                    &mut layers,
                )?;
                layers
            }
        };
        // Attach from the inside out: child, group-local motion, then placement.
        for layer in motion.iter().rev() {
            layer.attach_to(draws)?;
        }
        placement.attach_to(draws)
    }

    fn lifetime(&self, [a, b]: [f64; 2]) -> Result<[f64; 2]> {
        let first = self.first.unwrap_or(0.);
        let stop = self.stop.unwrap_or(f64::INFINITY);
        if first < 0. || first >= stop {
            return Err("invalid group lifetime");
        }
        let start = a.max(first);
        Ok([start, b.min(stop).max(start)])
    }

    pub(super) fn layout_frame(
        &mut self,
        parent: LayoutFrame,
        animations: &[Animation],
    ) -> Result<LayoutFrame> {
        let anchored = parent.anchored || self.anchor.is_some();
        let mut pose = None;
        if let Some(parent_pose) = parent.pose.filter(|_| !anchored) {
            let placement = Rc::new(self.layer.clone().standalone(animations)?);
            self.motion = match self.motion.take() {
                Some(Motion::DeclaredLayers { layers }) => Some(Motion::Layers {
                    layers: layers::definitions(layers, animations)?,
                }),
                motion => motion,
            };
            if let Some(base) = placement.layout_transform() {
                let outer = parent_pose.compose(base);
                pose = match &self.motion {
                    Some(Motion::Layers { layers }) => {
                        layers.iter().try_fold(outer, |space, layer| {
                            layer.layout_transform().map(|local| space.compose(local))
                        })
                    }
                    None => Some(outer),
                    Some(Motion::Tween { transform, .. })
                        if transform.is_none_or(|target| target == super::identity()) =>
                    {
                        Some(outer)
                    }
                    _ => None,
                };
            }
            self.placement = Some(placement);
        }
        Ok(LayoutFrame {
            pose,
            anchored,
            visible: self.lifetime(parent.visible)?,
        })
    }

    pub(super) fn enter(&self, parent: &Ancestry) -> Result<Ancestry> {
        let mut ancestry = parent.clone();
        ancestry.visible = Some(self.lifetime(parent.visible.unwrap_or([0., f64::INFINITY]))?);
        if let Some(clip) = &self.clip {
            let mut data = Vec::new();
            clip.encode_ancestor(&mut data, self.clock_start.or(self.first).unwrap_or(0.))?;
            ancestry.clips.push(data.into());
        }
        Ok(ancestry)
    }
}
impl Layer {
    pub(super) fn attach_to(self: &Rc<Self>, draws: &mut [Draw]) -> Result<()> {
        let fixed = self.static_transform()?;
        for draw in draws {
            if let Some((matrix, alpha)) = fixed {
                draw.transform = matrix.compose(Pose::from(draw.transform)).values();
                if let Some(Motion::Tween {
                    transform, opacity, ..
                }) = &mut draw.motion
                {
                    if let Some(target) = transform {
                        *target = matrix.compose(Pose::from(*target)).values();
                    }
                    if let Some(opacity) = opacity {
                        *opacity *= alpha;
                    }
                }
                draw.opacity *= alpha;
            } else {
                let mut layers = vec![self.clone()];
                Layer::append_motion(
                    draw.transform,
                    draw.opacity,
                    [draw.first, draw.stop],
                    draw.motion.take(),
                    &mut layers,
                )?;
                draw.transform = super::identity();
                draw.opacity = 1.;
                draw.motion = Some(Motion::Layers { layers });
            }
        }
        Ok(())
    }
}
