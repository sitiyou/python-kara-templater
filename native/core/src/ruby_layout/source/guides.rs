//! Vector marker slots break shaping runs and retain the original character range.
use super::{Glyph, Row, Style};
use crate::path::{guide, Contour};
use serde::Deserialize;
use std::{collections::HashMap, rc::Rc};

fn one() -> f64 {
    1.
}
#[derive(Clone, Deserialize)]
pub(super) struct Guide {
    path: Vec<Contour>,
    #[serde(default = "one")]
    advance: f64,
    size: Option<f64>,
}
pub(super) type Guides = HashMap<char, Guide>;

pub(super) fn parts<'a>(text: &'a str, guides: Option<&Guides>) -> Vec<(&'a str, bool)> {
    if text.is_empty() || guides.is_none() {
        return vec![(text, false)];
    }
    let mut parts = Vec::new();
    let mut start = 0;
    if let Some(guides) = guides.filter(|g| !g.is_empty()) {
        for (offset, ch) in text.char_indices() {
            if guides.contains_key(&ch) {
                if start < offset {
                    parts.push((&text[start..offset], false));
                }
                start = offset + ch.len_utf8();
                parts.push((&text[offset..start], true));
            }
        }
    }
    if start < text.len() {
        parts.push((&text[start..], false));
    }
    parts
}

pub(super) fn replace(
    row: &mut Row,
    glyphs: &mut [Glyph],
    style: &Style,
    guides: &Guides,
) -> Result<(), String> {
    let mut delta = 0.;
    for (g, c) in glyphs.iter_mut().zip(&mut row.cells) {
        c.move_by(delta, 0.);
        g.position[0] += delta;
        let mut chars = g.text.chars();
        let Some(guide) = chars
            .next()
            .and_then(|ch| guides.get(&ch))
            .filter(|_| chars.next().is_none())
        else {
            continue;
        };
        let baseline = c.baseline - c.bounds[1];
        let placed = guide::place(
            &guide.path,
            guide.size.unwrap_or(style.size),
            baseline,
            guide.advance,
        )?;
        delta += placed.advance - c.bounds[2];
        c.bounds[2] = placed.advance;
        c.baseline = c.bounds[1] + baseline / (style.scale_y / 100.);
        g.position[0] = c.bounds[0];
        let [x, y, w, h] = placed.ink;
        c.ink = Some([g.position[0] + x, g.position[1] + y, w, h]);
        g.guide = Some(Rc::new(placed.path));
    }
    row.bounds();
    Ok(())
}
