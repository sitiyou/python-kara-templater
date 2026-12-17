//! Face, outer stroke and halo paint for the waiting and sung states.
use super::{Error, Glow, PlacedCell, Rim, Role, TrackLayout, TrackLine};
use crate::gradient::Gradient;
use serde::Deserialize;
use std::{
    collections::{BTreeMap, HashMap},
    rc::Rc,
};

pub(super) type GlyphColors = HashMap<(usize, usize), (Option<u32>, Option<u32>)>;

#[derive(Clone, Copy, Default, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub(super) struct ChannelStyle {
    sung_fill: Option<u32>,
    sung_outline: Option<u32>,
    ruby_sung_fill: Option<u32>,
    ruby_sung_outline: Option<u32>,
}

impl ChannelStyle {
    fn body(self) -> (Option<u32>, Option<u32>) {
        (self.sung_fill, self.sung_outline)
    }

    fn ruby(self) -> (Option<u32>, Option<u32>) {
        (
            self.ruby_sung_fill.or(self.sung_fill),
            self.ruby_sung_outline.or(self.sung_outline),
        )
    }
}

pub(super) fn channel_colors(
    plan: &TrackLayout,
    palette: &BTreeMap<u8, ChannelStyle>,
) -> Result<GlyphColors, Error> {
    let mut colors = GlyphColors::new();
    if palette.is_empty() {
        return Ok(colors);
    }
    for line in &plan.lines {
        let layout = &line.layout;
        if layout.color_channels.is_empty() {
            continue;
        }
        let style = |unit, segment: usize| {
            let id = layout.segments(unit)[segment].0 .0;
            layout
                .color_channels
                .get(&id)
                .and_then(|channel| palette.get(channel))
                .copied()
                .unwrap_or_default()
        };
        let mut body_colors = Vec::with_capacity(layout.clocks.len());
        for unit in 0..layout.clocks.len() {
            let mut segments =
                (0..layout.segments(unit).len()).map(|segment| style(unit, segment).body());
            let first = segments.next().unwrap_or_default();
            if segments.any(|paint| paint != first) {
                return Err(Error::Message(format!(
                    "line {}: body unit {} has multiple channel styles; use independent lyric wipes or separate units",
                    line.id, unit
                )));
            }
            body_colors.push(first);
        }
        for cell in &layout.body.cells {
            if let Some(paint) = cell
                .unit
                .map(|unit| body_colors[unit])
                .filter(|p| *p != (None, None))
            {
                colors.insert((line.record, cell.slot), paint);
            }
        }
        for reading in &layout.readings {
            let paint = style(reading.unit, reading.segment).ruby();
            if paint != (None, None) {
                colors.extend(
                    reading
                        .row
                        .cells
                        .iter()
                        .map(|cell| ((line.record, cell.slot), paint)),
                );
            }
        }
    }
    Ok(colors)
}

#[derive(Clone, Default)]
pub(super) struct Accents(Option<Rc<GlyphColors>>);

impl Accents {
    pub(super) fn new(colors: GlyphColors) -> Self {
        Self((!colors.is_empty()).then(|| Rc::new(colors)))
    }
}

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
    pub(super) fn appearance(self, scale_border: bool) -> super::super::shapes::Appearance {
        super::super::shapes::Appearance {
            variable_blur: None,
            face_opacity: None,
            side: None,
            filled: self.filled,
            solid_backing: false,
            color: self.color,
            border: self.border,
            scale_border,
            blur: self.blur,
            outline_color: self.outline_color,
            shadow: self.shadow,
            shadow_color: self.shadow_color,
        }
    }
    pub(super) fn glow(self, glow: Option<Glow>) -> Self {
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
    pub(super) fn rim(&mut self, rim: Option<Rim>) -> Self {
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
    pub(super) fn face_paint(
        &self,
        cell: &PlacedCell,
        line: &TrackLine,
        waiting: bool,
    ) -> (Brush, Option<Gradient>) {
        let mut brush = if waiting {
            self.base
        } else {
            self.after.unwrap()
        };
        let mut gradient = self.gradients.get(line, cell, waiting);
        if !waiting {
            if let Some(&(fill, outline)) = self
                .accents
                .0
                .as_ref()
                .and_then(|m| m.get(&(line.record, cell.slot)))
            {
                if let Some(color) = fill {
                    brush.color = color;
                    if let Some(g) = &mut gradient {
                        g.fill = None;
                    }
                }
                if let Some(color) = outline {
                    brush.outline_color = color;
                    if let Some(g) = &mut gradient {
                        g.outline = None;
                    }
                }
                gradient = gradient.filter(|g| g.fill.is_some() || g.outline.is_some());
            }
        }
        (brush, gradient)
    }
    pub(super) fn glow(&self, before: Option<Glow>, after: Option<Glow>, blend: bool) -> Self {
        Self {
            variable_blur: None,
            base: self.base.glow(before),
            after: self.after.map(|p| p.glow(after)),
            blend,
            scanline: false,
            gradients: Default::default(),
            accents: Default::default(),
            ..self.clone()
        }
    }
    pub(super) fn secondary(&mut self, before: Option<Rim>, after: Option<Rim>) -> Self {
        Self {
            variable_blur: None,
            base: self.base.rim(before),
            after: self.after.as_mut().map(|p| p.rim(after)),
            gradients: Default::default(),
            accents: Default::default(),
            ..self.clone()
        }
    }
}
