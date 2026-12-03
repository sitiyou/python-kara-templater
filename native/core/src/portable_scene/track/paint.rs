//! Face, outer stroke and halo paint for the waiting and sung states.
use super::{Error, Glow, PlacedCell, Rim, Role, TrackLayout, TrackLine};
use crate::gradient::Gradient;
use serde::Deserialize;
use std::{collections::HashMap, rc::Rc};

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub(super) struct Accent {
    line: String,
    body: Option<[usize; 2]>,
    ruby: Option<[usize; 2]>,
    color: u32,
    outline_color: u32,
}

type GlyphColors = HashMap<(usize, usize), (u32, u32)>;

#[derive(Clone, Default)]
pub(super) struct Accents(Option<Rc<GlyphColors>>);

impl Accents {
    pub(super) fn prepare(plan: &TrackLayout, accents: &[Accent]) -> Result<Self, Error> {
        if accents.is_empty() {
            return Ok(Self::default());
        }
        let mut colors = HashMap::new();
        for accent in accents {
            let Some(line) = plan.lines.iter().find(|line| line.id == accent.line) else {
                continue;
            };
            let mut select = |cells: &[PlacedCell], offset: usize, span: [usize; 2]| {
                for cell in cells {
                    if span[0] <= offset + cell.start && offset + cell.end <= span[1] {
                        colors.insert(
                            (line.record, cell.slot),
                            (accent.color, accent.outline_color),
                        );
                    }
                }
            };
            let check = |span: [usize; 2], len: usize| -> Result<(), Error> {
                if span[0] >= span[1] || span[1] > len {
                    return Err(Error::Message(format!(
                        "invalid sung accent range on {}",
                        line.id
                    )));
                }
                Ok(())
            };
            if let Some(span) = accent.body {
                check(span, line.layout.body.text.chars().count())?;
                select(&line.layout.body.cells, 0, span);
            }
            if let Some(span) = accent.ruby {
                let mut offset = 0;
                for reading in &line.layout.readings {
                    select(&reading.row.cells, offset, span);
                    offset += reading.row.text.chars().count();
                }
                check(span, offset)?;
            }
        }
        Ok(Self(Some(Rc::new(colors))))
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
    pub(super) fn face_paint(
        &self,
        cell: &PlacedCell,
        line: &TrackLine,
        waiting: bool,
    ) -> (Brush, Option<Gradient>) {
        if !waiting {
            if let Some(&(color, outline_color)) = self
                .accents
                .0
                .as_ref()
                .and_then(|m| m.get(&(line.record, cell.slot)))
            {
                return (
                    Brush {
                        color,
                        outline_color,
                        ..self.after.unwrap()
                    },
                    None,
                );
            }
        }
        let brush = if waiting {
            self.base
        } else {
            self.after.unwrap()
        };
        (brush, self.gradients.get(line, cell, waiting))
    }
    pub(super) fn glow(&self, before: Option<Glow>, after: Option<Glow>, blend: bool) -> Self {
        Self {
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
            base: self.base.rim(before),
            after: self.after.as_mut().map(|p| p.rim(after)),
            gradients: Default::default(),
            accents: Default::default(),
            ..self.clone()
        }
    }
}
