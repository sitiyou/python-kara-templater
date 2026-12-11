//! Color the ordinary glyph mask by distance along its nearest outline.
use super::{scanline, Draw, Error, Font, PlacedCell, Role, Source, TrackLine};
use crate::gradient::{packed_stops, Axis};
use crate::path::Contour;
use crate::portable_scene::{GlslProgram, ShaderPaint};
use crate::records::{color_opacity, color_words};
use serde::Deserialize;
use std::{collections::HashMap, rc::Rc};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Settings {
    pub color: u32,
    pub scanline: Option<scanline::Settings>,
}

#[derive(PartialEq, Eq, Hash)]
enum Glyph<'a> {
    Text(&'a str),
    Guide(*const Vec<Contour>),
}

#[derive(Default)]
pub(super) struct Grids<'a>(HashMap<Glyph<'a>, Rc<[f32]>>);

impl<'a> Grids<'a> {
    pub(super) fn draw(
        &mut self,
        (role, cell, line): (&Role, &'a PlacedCell, &TrackLine),
        note: [f64; 2],
        band: Option<scanline::Brush>,
        fonts: &[&Font],
        draws: &mut Vec<Draw>,
    ) -> Result<(), Error> {
        let [first, stop] = line.display;
        let [start, release] = note;
        let active = [first.max(start), stop.min(release)];
        if active[0] >= active[1] || (cell.ink.is_none() && cell.guide.is_none()) {
            role.append(cell, line, Some(release), draws);
            return Ok(());
        }

        let mut draw = role.face_draw(cell, line, active, true);
        let shape = Rc::make_mut(draw.shape.as_mut().unwrap());
        let key = cell.guide.as_ref().map_or(Glyph::Text(&cell.text), |path| {
            Glyph::Guide(Rc::as_ptr(path))
        });
        let grid = match self.0.entry(key) {
            std::collections::hash_map::Entry::Occupied(e) => e.into_mut(),
            std::collections::hash_map::Entry::Vacant(e) => {
                let glyph;
                let path = match &shape.source {
                    Source::Text(text) => {
                        glyph = text.contours(fonts).map_err(Error::Message)?;
                        &glyph
                    }
                    Source::Guide(path) => path.as_ref(),
                    _ => return Err("ContourHighlight needs a glyph outline".into()),
                };
                let (data, length) =
                    crate::path::contour_highlight_grid(path, 2. + shape.border + shape.blur * 4.)?;
                if !length.is_finite() || length <= 0. {
                    return Err(
                        "ContourHighlight requires a visible outline with nonzero length".into(),
                    );
                }
                e.insert(
                    std::iter::once(length)
                        .chain(data.into_iter().skip(4))
                        .map(|v| v as f32)
                        .collect(),
                )
            }
        };

        let (sung, gradient) = role.face_paint(cell, line, false);
        let variable_alpha = gradient.as_ref().is_some_and(|g| g.translucent_fill());
        if variable_alpha || color_opacity(sung.color) < shape.face_alpha() {
            Rc::make_mut(&mut shape.paint).face_opacity =
                Some(color_opacity(sung.color) * f64::from(!variable_alpha));
        }
        // Header: grid offset, ramp axis, sung RGBA, scanline RGB and style.
        let mut parameters = vec![0., -1.];
        parameters.extend(color_words(sung.color).map(f32::from_bits));
        if let Some(band) = band {
            parameters.extend(
                color_words(band.color)
                    .map(f32::from_bits)
                    .into_iter()
                    .take(3),
            );
            parameters.extend(band.style.map(|v| v as f32));
        } else {
            parameters.extend([0.; 6]);
        }
        if let Some(g) = gradient.as_ref().filter(|g| g.fill.is_some()) {
            parameters[1] = f32::from(g.axis == Axis::Y);
            parameters.extend(packed_stops(g.fill.as_deref().unwrap()));
        }
        parameters[0] = parameters.len() as f32;
        parameters.extend_from_slice(grid);
        draw.clock_start = Some(start);
        draw.paint = Some(ShaderPaint {
            program: GlslProgram {
                source: "if(coverage>0. && (component==0 || (component==1 && item(data+11)>0.))) contourHighlight(data,local,basis,time/paintBorder,component,ink,alpha);".into(),
                functions: include_str!("../../../shaders/contour_highlight.glsl").into(),
            },
            parameters: parameters.into(),
            mask: None,
            border: (release - start) as f32,
        });

        if first < active[0] {
            draws.push(role.face_draw(cell, line, [first, active[0]], true));
        }
        draws.push(draw);
        if active[1] < stop {
            role.append_in(cell, line, [active[1], stop], Some(release), draws);
        }
        Ok(())
    }
}
