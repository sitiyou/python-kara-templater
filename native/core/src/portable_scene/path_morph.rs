//! Lower one continuous filled path morph to a bounded procedural coverage plane.
use super::{white, Draw, Error, GlslProgram, Plane, ShaderPaint};
use crate::{
    path::{morph, Contour},
    timeline::Rate,
};
use serde::Deserialize;
use std::collections::BTreeMap;

#[derive(Deserialize)]
pub(super) struct PathMorph {
    source: String,
    target: String,
    #[serde(default = "white")]
    color: u32,
    easing: Option<Rate>,
    #[serde(flatten)]
    draw: Draw,
}

impl PathMorph {
    pub(super) fn lower(self, paths: &BTreeMap<String, Vec<Contour>>) -> Result<Draw, Error> {
        let mut draw = self.draw;
        if draw.shape.is_some()
            || draw.shape_ref.is_some()
            || draw.paint.is_some()
            || !draw.planes.is_empty()
        {
            return Err("a path morph supplies its own geometry and coverage".into());
        }
        let get = |name: &str| {
            paths
                .get(name)
                .ok_or_else(|| Error::Message(format!("unknown path in PathMorph: {name}")))
        };
        let duration = (draw.stop - draw.first) as f32;
        if !duration.is_finite() || duration <= 0. {
            return Err("path morph requires a positive finite duration".into());
        }
        let geom = morph::prepare(
            get(&self.source)?,
            get(&self.target)?,
            duration,
            self.easing.map_or(7, Rate::shader_code),
            0.,
        )?;
        let [x, y, w, h] = geom.bounds;
        draw.planes.push(Plane {
            x,
            y,
            width: w as u32,
            height: h as u32,
            offset: 0,
            length: 0,
            solid: true,
            color: self.color,
            kind: 0,
        });
        draw.paint = Some(ShaderPaint {
            program: GlslProgram {
                source: include_str!("../../shaders/path_morph.glsl").into(),
                functions: Default::default(),
            },
            parameters: geom.data.into(),
            mask: None,
            border: 0.,
        });
        Ok(draw)
    }
}
