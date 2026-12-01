//! Choose backing layers and their common sweep margin for a painted glyph.
use serde::Deserialize;

pub(crate) fn opaque() -> f64 {
    1.
}

#[derive(Clone, Copy, Default, Deserialize)]
pub(crate) struct Glow {
    pub color: u32,
    #[serde(default)]
    pub border: f64,
    #[serde(default)]
    pub blur: f64,
    #[serde(default = "opaque")]
    #[allow(dead_code)]
    pub opacity: f64,
}

#[derive(Clone, Copy, Default, Deserialize)]
pub(crate) struct Rim {
    pub color: u32,
    pub width: f64,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct Paint {
    #[serde(default)]
    pub border: f64,
    #[serde(default)]
    pub blur: f64,
    #[serde(default)]
    pub shadow_x: f64,
    #[serde(default = "opaque")]
    #[allow(dead_code)]
    pub opacity: f64,
    #[serde(default)]
    pub rim_width: f64,
    pub glow: Option<Glow>,
}

impl Paint {
    pub(crate) fn margin(&self) -> f64 {
        let face = self.border + self.rim_width + 4. * self.blur + self.shadow_x.abs() + 4.;
        self.glow
            .map_or(face, |g| face.max(g.border + 4. * g.blur + 4.))
    }

}
