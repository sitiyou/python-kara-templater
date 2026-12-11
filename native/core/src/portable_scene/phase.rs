//! Fit reusable operations to a display phase shared by a lyric unit and its readings.
use super::{layers::Layer, Motion};
use crate::{
    timeline::Rate,
    transitions::preset::{Playback, PlaybackSet},
};
use serde::Deserialize;
use std::rc::Rc;

#[derive(Deserialize)]
#[serde(tag = "type", rename_all = "camelCase", deny_unknown_fields)]
enum Operation {
    Slide { offset: [f64; 2], curve: Rate },
    Motion { motion: Motion },
}

#[derive(Default, Deserialize)]
#[serde(rename_all = "lowercase")]
enum Target {
    #[default]
    Both,
    Body,
    Ruby,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Phase {
    cycle: Vec<Operation>,
    #[serde(default)]
    target: Target,
    #[serde(default)]
    stagger: f64,
}

#[derive(Clone)]
enum Bound {
    Slide([f64; 2], Rate),
    Layers(Vec<Rc<Layer>>),
}

pub(crate) struct Pattern {
    cycle: Vec<Bound>,
    roles: [bool; 2],
    stagger: f64,
}
impl Phase {
    pub(crate) fn bind(&self, em: f64) -> Result<Pattern, &'static str> {
        if self.cycle.is_empty() || !(0.0..1.0).contains(&self.stagger) {
            return Err("phase needs a nonempty cycle and stagger in [0, 1)");
        }
        let cycle = self
            .cycle
            .iter()
            .map(|op| {
                Ok(match op {
                    Operation::Slide { offset, curve } => {
                        Bound::Slide(offset.map(|v| v * em), *curve)
                    }
                    Operation::Motion { motion } => Bound::Layers(Layer::phase_template(motion)?),
                })
            })
            .collect::<Result<_, &'static str>>()?;
        Ok(Pattern {
            cycle,
            roles: [
                !matches!(self.target, Target::Ruby),
                !matches!(self.target, Target::Body),
            ],
            stagger: self.stagger,
        })
    }
}

impl Pattern {
    pub(crate) fn fade() -> Self {
        Self {
            cycle: vec![Bound::Slide([0., 0.], Rate::EaseOut)],
            roles: [true, true],
            stagger: 0.,
        }
    }
    pub(crate) fn play(
        &self,
        out: &mut PlaybackSet,
        layout: &crate::ruby_layout::source::EventLayout,
        entering: bool,
        start: f64,
        total: f64,
        pivots: &[Option<[f64; 4]>],
    ) {
        if total <= 0. {
            return;
        }
        if let [Bound::Slide(offset, rate)] = self.cycle.as_slice() {
            if self.stagger == 0. && self.roles == [true, true] {
                let (effect, parameters) = if *offset == [0., 0.] {
                    (if entering { "FadeIn" } else { "FadeOut" }, vec![])
                } else {
                    ("Slide", vec![offset[0], offset[1], f64::from(entering), 0.])
                };
                out.line.push(Playback {
                    effect,
                    parameters,
                    start,
                    duration: total,
                    pivot: None,
                    rate: *rate,
                    progress: [0., 1.],
                });
                return;
            }
        }
        let duration = total * (1. - self.stagger);
        let count = layout.clocks.len();
        let at = |unit: usize| {
            start + total * self.stagger * unit as f64 / count.saturating_sub(1).max(1) as f64
        };
        let mut fitted = std::collections::HashMap::new();
        let mut attach = |slot: usize, unit: usize| {
            let begin = at(unit);
            let pivot = pivots[unit].map(|[l, t, r, b]| [(l + r) / 2., (t + b) / 2.]);
            match &self.cycle[unit % self.cycle.len()] {
                Bound::Slide([dx, dy], rate) => {
                    if entering && begin > start {
                        out.push(
                            slot,
                            Playback {
                                effect: "hide",
                                start,
                                duration: begin - start,
                                parameters: vec![],
                                pivot,
                                rate: Rate::Linear,
                                progress: [0., 1.],
                            },
                        );
                    }
                    out.push(
                        slot,
                        Playback {
                            effect: "Slide",
                            start: begin,
                            duration,
                            parameters: vec![*dx, *dy, f64::from(entering), 0.],
                            pivot,
                            rate: *rate,
                            progress: [0., 1.],
                        },
                    );
                }
                Bound::Layers(layers) => {
                    let layers = fitted
                        .entry((unit % self.cycle.len(), begin.to_bits()))
                        .or_insert_with(|| Layer::place_template(layers, begin, duration));
                    out.attach(slot, layers, pivot);
                }
            }
        };
        if self.roles[0] {
            for cell in &layout.body.cells {
                if let Some(unit) = cell.unit {
                    attach(cell.slot, unit);
                }
            }
        }
        if self.roles[1] {
            for row in &layout.readings {
                for cell in &row.row.cells {
                    attach(cell.slot, row.unit);
                }
            }
        }
    }
}
