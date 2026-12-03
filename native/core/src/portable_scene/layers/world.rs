//! Sample delayed world-space dependencies into a reusable affine motion layer.
use super::{capture, channels, Call, Curve, Layer, Pose, Result};
use crate::scene::boundaries::{collect, Delayed, Links};
use crate::{
    affine::State,
    timeline::samples::{grid, LIMIT},
};
use serde::Deserialize;
use std::{collections::HashMap, rc::Rc};

use channels::{GEOMETRY, POSITION};
const BITS: [u32; 8] = [1, 1, 2, 2, 4, 4, 8, 16];

#[derive(Clone, Deserialize)]
#[serde(rename_all = "camelCase")]
struct Follow {
    target: usize,
    #[serde(default)]
    offset: [f64; 2],
    #[serde(default)]
    delay: f64,
    #[serde(default = "super::one")]
    opacity_factor: f64,
    #[serde(default = "position", deserialize_with = "channels::read")]
    channels: u32,
}
fn position() -> u32 {
    POSITION
}

#[derive(Clone, Deserialize)]
struct Node {
    layer: usize,
    lifetime: [f64; 2],
    parent: Option<usize>,
    follow: Option<Follow>,
    #[serde(default)]
    breakpoints: Vec<f64>,
}

#[derive(Clone, Deserialize)]
pub(super) struct World {
    nodes: Vec<Node>,
    window: [f64; 2],
    fps: f64,
}

type Key = (usize, u64);
impl World {
    fn key(&self, index: usize, time: f64) -> Key {
        let [lo, hi] = self.nodes[index].lifetime;
        (index, time.clamp(lo, hi).to_bits())
    }

    // Evaluate only requested (node, clamped timestamp) pairs. One node may
    // appear at different times on two branches of a delayed reference.
    fn at(&self, layers: &[Rc<Layer>], masks: &[u32], time: f64) -> Result<[f64; 8]> {
        let root = self.key(self.nodes.len() - 1, time);
        let mut values: HashMap<Key, [f64; 8]> = HashMap::new();
        let mut pending = vec![(root, false)];
        while let Some((key @ (i, ticks), visited)) = pending.pop() {
            if values.contains_key(&key) {
                continue;
            }
            let t = f64::from_bits(ticks);
            let node = &self.nodes[i];
            let parent = node.parent.map(|p| self.key(p, t));
            let target = node
                .follow
                .as_ref()
                .map(|f| self.key(f.target, t - f.delay));
            if !visited {
                pending.push((key, true));
                pending.extend(parent.into_iter().chain(target).map(|k| (k, false)));
                continue;
            }
            let local = &layers[node.layer];
            let mut pose = capture::at(&local.base, &local.calls, t)?.geometry();
            if let Some(p) = parent {
                pose = State::from(values[&p]).sample(0, pose).values();
            }
            if let (Some(f), Some(k)) = (&node.follow, target) {
                let mut followed = values[&k];
                followed[0] += f.offset[0];
                followed[1] += f.offset[1];
                followed[7] *= f.opacity_factor;
                for (j, bit) in BITS.into_iter().enumerate() {
                    if masks[i] & bit != 0 {
                        pose[j] = followed[j];
                    }
                }
            }
            if values.len() == LIMIT {
                return Err("too many world dependency samples");
            }
            values.insert(key, pose);
        }
        Ok(values[&root])
    }

    fn validate(&self, layers: &[Rc<Layer>]) -> Result<Vec<u32>> {
        let mut masks = Vec::with_capacity(self.nodes.len());
        for (i, node) in self.nodes.iter().enumerate() {
            let local = layers.get(node.layer).ok_or("unknown local motion layer")?;
            let [lo, hi] = node.lifetime;
            if lo < 0. || lo >= hi {
                return Err("invalid world node lifetime");
            }
            local.base.validate()?;
            for call in local.calls.iter() {
                call.validate_capture()?;
            }
            if node.parent.is_some_and(|p| p >= i) {
                return Err("world parent must precede its child");
            }
            let mut mask = 0;
            if let Some(f) = &node.follow {
                mask = f.channels;
                if mask == 0
                    || mask & !31 != 0
                    || !(0. ..=1.).contains(&f.opacity_factor)
                    || f.target >= i
                {
                    return Err("invalid world follow target, channels or opacity factor");
                }
            }
            masks.push(mask);
        }
        Ok(masks)
    }

    fn sample_times(&self, layers: &[Rc<Layer>]) -> Result<Vec<f64>> {
        let breaks = collect(
            self.nodes.len(),
            Some(self.window),
            |i| {
                let node = &self.nodes[i];
                Links {
                    parent: node.parent,
                    follow: node.follow.as_ref().map(|f| Delayed {
                        target: f.target,
                        delay: f.delay,
                    }),
                }
            },
            |i, [lo, hi], points| {
                let inside = |t: &f64| lo <= *t && *t <= hi;
                let node = &self.nodes[i];
                let local = &layers[node.layer];
                points.extend(
                    node.breakpoints
                        .iter()
                        .chain(&node.lifetime)
                        .copied()
                        .filter(inside),
                );
                for call in local.calls.iter() {
                    points.extend(
                        [call.start, call.start + call.duration]
                            .into_iter()
                            .filter(inside),
                    );
                    let first = call.samples.partition_point(|s| s.0 < lo);
                    let stop = call.samples.partition_point(|s| s.0 <= hi);
                    points.extend(call.samples[first..stop].iter().map(|s| s.0));
                }
            },
        )?;
        grid(self.window[0], self.window[1], self.fps, &breaks)
            .ok_or("invalid world sample clock or too many samples")
    }

    pub(super) fn layer(self, layers: &[Rc<Layer>]) -> Result<Layer> {
        let [first, stop] = self.window;
        if self.nodes.is_empty() || first >= stop {
            return Err("world motion needs nodes and a positive window");
        }
        let masks = self.validate(layers)?;
        let times = self.sample_times(layers)?;
        let mut samples = Vec::new();
        for t in times.into_iter().take_while(|t| *t < stop) {
            let mut pose = Pose::default();
            pose.set_geometry(State::from(self.at(layers, &masks, t)?));
            pose.validate()?;
            if samples.last().is_none_or(|(_, previous)| *previous != pose) {
                samples.push((t, pose));
            }
        }
        if samples.len() == 1 {
            return Ok(Layer {
                base: samples.pop().unwrap().1,
                calls: Rc::default(),
            });
        }
        let call = Call {
            effect: "SamplePose".into(),
            options: 0,
            parameters: Vec::new(),
            channels: GEOMETRY,
            start: first,
            duration: stop - first,
            hold: true,
            captured: None,
            capture_base: false,
            capture_at_start: false,
            samples,
            note_pulse: false,
            curve: Curve::default(),
            progress_scale: 1.,
            progress_offset: 0.,
        };
        Ok(Layer {
            base: Pose::default(),
            calls: Rc::new(vec![call]),
        })
    }
}
