//! Independent lyric wipes bound to shaped glyphs and paint channels.
use super::{
    selection::{Clock, Span, Target as SelectionTarget},
    Error, TrackLayout,
};
use serde::Deserialize;
use std::collections::HashMap;

#[derive(Clone, Copy, Deserialize)]
#[serde(rename_all = "lowercase")]
pub(super) enum Target {
    Fill,
    Outline,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Wipe {
    span: Span,
    time: [f64; 2],
    color: u32,
    target: Target,
}

#[derive(Clone, Copy)]
pub(super) struct Sweep {
    pub range: [usize; 2],
    pub parts: [[f64; 4]; 1],
    pub color: u32,
}

#[derive(Default)]
pub(super) struct Glyph {
    pub fill: Option<Sweep>,
    pub outline: Option<Sweep>,
}

#[derive(Default)]
pub(super) struct Bindings(HashMap<(usize, usize), Glyph>);

impl Wipe {
    pub fn line(&self) -> Result<&str, Error> {
        self.span
            .line
            .as_deref()
            .filter(|id| !id.is_empty())
            .ok_or_else(|| "an independent wipe needs a source line ID".into())
    }

    pub fn window(&self) -> Result<[f64; 2], Error> {
        let [start, end] = self.time;
        if !start.is_finite() || !end.is_finite() || start < 0. || start >= end {
            return Err("an independent wipe needs a positive time interval".into());
        }
        Ok(self.time)
    }
}

impl Bindings {
    pub fn prepare(plan: &TrackLayout, wipes: &[Wipe]) -> Result<Self, Error> {
        let mut out = Self::default();
        for wipe in wipes {
            let id = wipe.line()?;
            let line = plan
                .lines
                .iter()
                .find(|l| wipe.span.matches(l))
                .ok_or_else(|| Error::Message(format!("unknown independent wipe line: {id}")))?;
            let [start, end] = wipe.window()?;
            let target = SelectionTarget::Both;
            for range in wipe.span.ranges(&line.layout, &target)? {
                let selected =
                    wipe.span
                        .select_range(&line.layout, &target, &Clock::Span, range)?;
                if matches!(wipe.target, Target::Outline)
                    && plan.style.border == 0.
                    && plan.ruby_style.border == 0.
                {
                    return Err("an outline wipe needs a visible outline".into());
                }
                for (slot, _) in selected {
                    let glyph = out.0.entry((line.record, slot)).or_default();
                    let channel = match wipe.target {
                        Target::Fill => &mut glyph.fill,
                        Target::Outline => &mut glyph.outline,
                    };
                    if channel
                        .replace(Sweep {
                            range,
                            parts: [[start, end, 0., 1.]],
                            color: wipe.color,
                        })
                        .is_some()
                    {
                        return Err(Error::Message(format!(
                            "line {id}: independent wipes target the same glyph and paint channel"
                        )));
                    }
                }
            }
        }
        Ok(out)
    }

    pub fn get(&self, record: usize, slot: usize) -> Option<&Glyph> {
        self.0.get(&(record, slot))
    }
}
