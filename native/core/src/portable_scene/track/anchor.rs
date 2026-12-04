//! Attach arbitrary scene children to the same fitted transform as a lyric cell.
use super::{
    cell_placement,
    effects::Bindings,
    selection::{Clock, Span, Target},
    Error, Prepared,
};
use crate::portable_scene::{layers::Layer, Draw};
use serde::Deserialize;
use std::rc::Rc;

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub(in crate::portable_scene) struct Anchor {
    span: Span,
    target: Target,
    #[serde(default)]
    cell: usize,
    track: Option<usize>,
    detach_at: Option<f64>,
}
pub(in crate::portable_scene) struct Placement {
    outer: Vec<Rc<Layer>>,
    center: Rc<Layer>,
    motions: Vec<(f64, Vec<Rc<Layer>>)>,
    display: [f64; 2],
    detach_at: Option<f64>,
}
impl Anchor {
    pub(in crate::portable_scene) fn bind(&self, tracks: &[&Prepared]) -> Result<Placement, Error> {
        let mut matches = tracks
            .iter()
            .enumerate()
            .filter(|(i, _)| self.track.is_none_or(|n| *i == n))
            .flat_map(|(_, p)| {
                p.plan
                    .lines
                    .iter()
                    .filter(|l| self.span.matches(l))
                    .map(move |l| (*p, l))
            });
        let (track, line) = matches
            .next()
            .ok_or("lyric anchor has no matching line in its sibling tracks")?;
        if matches.next().is_some() {
            return Err("ambiguous lyric anchor; specify its line and track".into());
        }
        if matches!(self.target, Target::Both) {
            return Err("lyric anchor needs one glyph role".into());
        }
        let hits = self
            .span
            .select(&line.layout, &self.target, &Clock::Syllable)?;
        let &(slot, _) = hits
            .get(self.cell)
            .ok_or("lyric anchor cell outside selection")?;
        let (cell, style) = if let Some(c) = line.layout.body.cells.get(slot) {
            (c, &track.plan.style)
        } else {
            let c = line
                .layout
                .readings
                .iter()
                .flat_map(|r| &r.row.cells)
                .find(|c| c.slot == slot)
                .ok_or("unknown reading anchor cell")?;
            (c, &track.plan.ruby_style)
        };
        let (transform, mut layers) =
            cell_placement(cell, line, style, line.transitions.glyph(slot), true);
        layers.insert(0, Layer::fixed(transform));
        let [sx, sy] = cell.scale(style);
        let [x, y, w, h] = cell.bounds;
        let dx = x + w / 2. - cell.position[0];
        let dy = y + h / 2. - cell.position[1];
        let (sin, cos) = cell.rotation.to_radians().sin_cos();
        let center = Layer::fixed([
            1.,
            0.,
            0.,
            1.,
            (cos * dx + sin * dy) / sx,
            (cos * dy - sin * dx) / sy,
        ]);
        if self
            .detach_at
            .is_some_and(|t| t < line.display[0] || t >= line.display[1])
        {
            return Err("lyric anchor birth must be inside its target display interval".into());
        }
        let bindings = &track.output.bindings;
        let motions = if bindings.needs_refit(&track.plan) {
            Bindings::prepare(&track.plan, &track.output.effects)?.motions(line.record, slot)
        } else {
            bindings.motions(line.record, slot)
        };
        Ok(Placement {
            outer: layers,
            center,
            motions,
            display: line.display,
            detach_at: self.detach_at,
        })
    }
}
impl Placement {
    fn layers_at(&self, time: f64) -> impl Iterator<Item = &Rc<Layer>> {
        self.outer
            .iter()
            .chain(
                self.motions
                    .iter()
                    .filter(move |(t, _)| *t <= time)
                    .flat_map(|(_, m)| m),
            )
            .chain(std::iter::once(&self.center))
    }
    pub(in crate::portable_scene) fn attach(
        self,
        mut children: Vec<Draw>,
        out: &mut Vec<Draw>,
    ) -> Result<(), Error> {
        if let Some(t) = self.detach_at {
            let layers = self
                .layers_at(t)
                .map(|l| l.freeze(t))
                .collect::<Result<Vec<_>, _>>()?;
            for l in layers.iter().rev() {
                l.attach_to(&mut children)?;
            }
            for mut draw in children {
                let [lo, hi] = draw.ancestry.visible.unwrap_or([draw.first, draw.stop]);
                if t < hi {
                    draw.ancestry.visible = Some([lo.max(t), hi]);
                    out.push(draw);
                }
            }
            return Ok(());
        }
        let mut times = self.display.to_vec();
        times.extend(
            self.motions
                .iter()
                .map(|(t, _)| *t)
                .filter(|&t| t > self.display[0] && t < self.display[1]),
        );
        times.sort_by(f64::total_cmp);
        times.dedup();
        for interval in times.windows(2) {
            let mut slice: Vec<_> = children
                .iter()
                .filter_map(|d| {
                    let [lo, hi] = d.ancestry.visible.unwrap_or([d.first, d.stop]);
                    let range = [
                        lo.max(d.first).max(interval[0]),
                        hi.min(d.stop).min(interval[1]),
                    ];
                    if range[0] >= range[1] {
                        return None;
                    }
                    let mut draw = d.clone();
                    draw.ancestry.visible = Some(range);
                    Some(draw)
                })
                .collect();
            let layers: Vec<_> = self.layers_at(interval[0]).collect();
            for l in layers.into_iter().rev() {
                l.attach_to(&mut slice)?;
            }
            out.extend(slice);
        }
        Ok(())
    }
}
