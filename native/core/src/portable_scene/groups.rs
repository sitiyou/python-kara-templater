//! Apply nested scene clocks, placements and screen clips to a drawable leaf.
use super::{
    layers::{Definition, Layer},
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
    #[serde(flatten)]
    pub(super) layer: Definition,
    pub draws: Vec<super::composition::Input>,
}

#[derive(Clone, Default)]
pub(super) struct Ancestry {
    pub visible: Option<[f64; 2]>,
    pub clips: Vec<Rc<[u8]>>,
}

impl Group {
    pub(super) fn enter(&self, parent: &Ancestry) -> Result<Ancestry> {
        let first = self.first.unwrap_or(0.);
        let stop = self.stop.unwrap_or(f64::INFINITY);
        if first < 0. || first >= stop {
            return Err("invalid group lifetime");
        }
        let [a, b] = parent.visible.unwrap_or([0., f64::INFINITY]);
        let mut ancestry = parent.clone();
        ancestry.visible = Some([a.max(first), b.min(stop)]);
        if let Some(clip) = &self.clip {
            let mut data = Vec::new();
            clip.encode_ancestor(&mut data, self.clock_start.unwrap_or(first))?;
            ancestry.clips.push(data.into());
        }
        Ok(ancestry)
    }
}
impl Layer {
    pub(super) fn attach(self: &Rc<Self>, draw: &mut Draw) -> Result<()> {
        if let Some((matrix, alpha)) = self.static_transform()? {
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
            return Ok(());
        }
        let mut layers = vec![self.clone()];
        Layer::append_draw(draw, &mut layers)?;
        draw.transform = super::identity();
        draw.opacity = 1.;
        draw.motion = Some(Motion::Layers { layers });
        Ok(())
    }
}
