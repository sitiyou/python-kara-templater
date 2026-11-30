//! Face, outer stroke and halo paint for the waiting and sung states.
use super::{Glow, Rim, Role};

#[derive(Clone, Copy)]
pub(super) struct Brush {
    pub color: u32,
    pub outline_color: u32,
    pub border: f64,
    pub blur: f64,
    pub opacity: f64,
    pub filled: bool,
    pub shadow: [f64; 2],
    pub shadow_color: u32,
}
impl Brush {
    fn glow(self, glow: Option<Glow>) -> Self {
        let g = glow.unwrap_or_default();
        Self {
            color: g.color,
            outline_color: g.color,
            border: g.border,
            blur: g.blur,
            opacity: g.opacity,
            shadow: [0.; 2],
            ..self
        }
    }
    fn rim(&mut self, rim: Option<Rim>) -> Self {
        let r = rim.unwrap_or_default();
        let outline = Self {
            color: r.color,
            outline_color: r.color,
            border: self.border + r.width,
            filled: false,
            blur: 0.,
            opacity: if r.width > 0. { self.opacity } else { 0. },
            ..*self
        };
        if r.width > 0. {
            self.shadow = [0.; 2];
        }
        outline
    }
}
impl Role {
    pub(super) fn glow(&self, before: Option<Glow>, after: Option<Glow>, blend: bool) -> Self {
        Self {
            base: self.base.glow(before),
            after: self.after.map(|p| p.glow(after)),
            blend,
            scanline: false,
            gradients: Default::default(),
            ..self.clone()
        }
    }
    pub(super) fn secondary(&mut self, before: Option<Rim>, after: Option<Rim>) -> Self {
        Self {
            base: self.base.rim(before),
            after: self.after.as_mut().map(|p| p.rim(after)),
            gradients: Default::default(),
            ..self.clone()
        }
    }
}
