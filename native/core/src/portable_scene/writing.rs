//! A length-trimmed contour and the crossfade to its ordinary draw.
use super::{layers::Layer, Draw, Error, GlslProgram, Motion, Plane, ShaderPaint};
use crate::{path::Contour, timeline::Rate, transitions::preset::Playback};
use std::rc::Rc;

#[derive(Clone, Copy)]
pub(super) struct Phase {
    pub window: [f64; 2],
    pub entering: bool,
}

impl Phase {
    fn middle(self) -> f64 {
        f64::midpoint(self.window[0], self.window[1])
    }

    fn fade(self) -> Playback {
        let [start, stop] = self.window;
        let middle = self.middle();
        let [start, stop] = if self.entering {
            [middle, stop]
        } else {
            [start, middle]
        };
        Playback {
            effect: if self.entering { "FadeIn" } else { "FadeOut" },
            start,
            duration: stop - start,
            parameters: Vec::new(),
            progress: [0., 1.],
            rate: Rate::Linear,
            pivot: None,
        }
    }
}

pub(super) struct Face {
    window: [f64; 2],
    fade: Rc<Layer>,
}

impl Face {
    pub(super) fn new(phases: impl Iterator<Item = Phase> + Clone) -> Option<Self> {
        let mut window = [0., f64::INFINITY];
        let rules: Vec<_> = phases.clone().map(Phase::fade).collect();
        let fade = Layer::transitions(rules.iter(), [0.; 2], [1.; 2], 0.)?;
        for phase in phases {
            window[usize::from(!phase.entering)] = phase.middle();
        }
        Some(Self { window, fade })
    }

    // Change visibility independently of the draw's clock. Wipes, bands and
    // materials still use their original times on either side of the handoff.
    pub(super) fn apply(&self, draw: &mut Draw) -> bool {
        let [start, stop] = draw.ancestry.visible.unwrap_or([draw.first, draw.stop]);
        let visible = [start.max(self.window[0]), stop.min(self.window[1])];
        if visible[0] >= visible[1] {
            return false;
        }
        draw.ancestry.visible = Some(visible);
        let motion = draw
            .motion
            .get_or_insert_with(|| Motion::Layers { layers: Vec::new() });
        let Motion::Layers { layers } = motion else {
            unreachable!("writing uses composed motion")
        };
        layers.insert(0, self.fade.clone());
        true
    }
}

pub(super) struct Ink {
    plane: Plane,
    grid: Rc<[f32]>,
}

impl Ink {
    pub(super) fn new(path: &[Contour], radius: f64) -> Result<Self, Error> {
        if path.is_empty() {
            return Err("writing requires a visible glyph contour".into());
        }
        let (grid, length) = crate::path::writing_grid(path, radius + 1.)?;
        if length == 0. {
            return Err("writing requires a contour with nonzero length".into());
        }
        let plane = Plane {
            x: grid[0],
            y: grid[1],
            width: grid[2] as u32,
            height: grid[3] as u32,
            offset: 0,
            length: 0,
            solid: true,
            color: super::white(),
            kind: 0,
        };
        Ok(Self {
            plane,
            grid: [radius, length]
                .into_iter()
                .chain(grid.into_iter().skip(4))
                .map(|n| n as f32)
                .collect(),
        })
    }

    pub(super) fn paint(&self, draw: &mut Draw, phase: Phase, color: u32) {
        draw.shape = None;
        draw.clock_start = Some(phase.window[0]);
        draw.planes.push(Plane {
            color,
            ..self.plane
        });
        draw.paint = Some(ShaderPaint {
            program: GlslProgram {
                source: if phase.entering {
                    "writeContour(data,local,time/paintBorder,coverage,alpha);"
                } else {
                    "writeContour(data,local,1.-time/paintBorder,coverage,alpha);"
                }
                .into(),
                functions: include_str!("../../shaders/write_contour.glsl").into(),
            },
            parameters: self.grid.clone(),
            mask: None,
            // The paint parameter carries the duration separately from the shared grid.
            border: (phase.window[1] - phase.window[0]) as f32,
        });
    }
}
