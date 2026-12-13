//! Fit a handwriting phase to the row and stagger its visible body and ruby cells.
use super::{Draw, Error, Font, PlacedCell, Role, TrackLayout, TrackLine};
use crate::{
    path::Contour,
    portable_scene::{
        shapes::Source,
        writing::{Face, Ink, Phase},
    },
};
use std::{collections::HashMap, rc::Rc};

#[derive(Hash, PartialEq, Eq)]
enum Geometry<'a> {
    Text(&'a str),
    Guide(*const Vec<Contour>),
}

type Outlines<'a> = HashMap<Geometry<'a>, Ink>;

fn phase(
    display: [f64; 2],
    total: f64,
    stagger: f64,
    index: usize,
    count: usize,
    entering: bool,
) -> Option<Phase> {
    let spread = if count > 1 { total * stagger } else { 0. };
    let offset = spread * index as f64 / count.saturating_sub(1).max(1) as f64;
    let window = if entering {
        [display[0] + offset, display[0] + total - (spread - offset)]
    } else {
        [display[1] - total + (spread - offset), display[1] - offset]
    };
    let middle = f64::midpoint(window[0], window[1]);
    (window[0] < middle && middle < window[1]).then_some(Phase { window, entering })
}

#[derive(Default)]
pub(super) struct Writing {
    faces: HashMap<(usize, usize), Face>,
    outlines: Vec<Draw>,
}

impl Writing {
    pub(super) fn prepare(
        plan: &TrackLayout,
        [body, ruby]: [&Role; 2],
        fonts: &[&Font],
    ) -> Result<Self, Error> {
        let mut writing = Self::default();
        let mut outlines = [Outlines::new(), Outlines::new()];
        for line in &plan.lines {
            let timing = line.schedule.writing(line.occupancy.singing, line.display);
            if timing.iter().all(|&(duration, _)| duration == 0.) {
                continue;
            }
            let stagger = line.schedule.phases.stagger;
            let layout = &line.layout;
            let body_cells = || layout.body.cells.iter().filter(|c| c.has_ink());
            let ruby_cells = || {
                layout.readings.iter().flat_map(|r| {
                    r.row
                        .cells
                        .iter()
                        .filter(|c| c.has_ink())
                        .map(|cell| (r.unit, cell))
                })
            };
            let counts = [body_cells().count(), ruby_cells().count()];
            let mut hosts = vec![None; layout.clocks.len()];
            for (i, cell) in body_cells().enumerate() {
                if let Some(unit) = cell.unit {
                    hosts[unit].get_or_insert(i);
                }
            }
            for (reading, index, host, cell) in body_cells()
                .enumerate()
                .map(|(i, c)| (false, i, Some(i), c))
                .chain(
                    ruby_cells()
                        .enumerate()
                        .map(|(i, (unit, c))| (true, i, hosts[unit], c)),
                )
            {
                let role = usize::from(reading);
                let phases =
                    timing
                        .into_iter()
                        .enumerate()
                        .filter_map(|(side, (total, individual))| {
                            if total == 0. {
                                return None;
                            }
                            if side == 1 && line.schedule.post_sweep.is_some() {
                                let [start, duration] = line.transitions.post[cell.slot]?;
                                return Some(Phase {
                                    window: [start, start + duration],
                                    entering: false,
                                });
                            }
                            if reading && (individual || host.is_none()) {
                                phase(line.display, total, stagger, index, counts[1], side == 0)
                            } else {
                                phase(
                                    line.display,
                                    total,
                                    stagger,
                                    host.unwrap(),
                                    counts[0],
                                    side == 0,
                                )
                            }
                        });
                writing.cell(
                    [body, ruby][role],
                    line,
                    cell,
                    phases,
                    &mut outlines[role],
                    fonts,
                )?;
            }
        }
        Ok(writing)
    }

    fn cell<'a>(
        &mut self,
        role: &Role,
        line: &TrackLine,
        cell: &'a PlacedCell,
        phases: impl Iterator<Item = Phase> + Clone,
        outlines: &mut Outlines<'a>,
        fonts: &[&Font],
    ) -> Result<(), Error> {
        let Some(face) = Face::new(phases.clone()) else {
            return Ok(());
        };
        for phase in phases {
            let waiting = phase.entering || role.after.is_none();
            let (brush, gradient) = role.face_paint(cell, line, waiting);
            let mut draw = role.draw(cell, line, phase.window, brush);
            let key = cell.guide.as_ref().map_or(Geometry::Text(&cell.text), |p| {
                Geometry::Guide(Rc::as_ptr(p))
            });
            let ink = match outlines.entry(key) {
                std::collections::hash_map::Entry::Occupied(entry) => entry.into_mut(),
                std::collections::hash_map::Entry::Vacant(entry) => {
                    let glyph;
                    let path = match &draw.shape.as_ref().unwrap().source {
                        Source::Text(text) => {
                            glyph = text.contours(fonts).map_err(Error::Message)?;
                            &glyph
                        }
                        Source::Guide(path) => path.as_ref(),
                        _ => return Err("expected a lyric contour".into()),
                    };
                    entry.insert(Ink::new(path, (role.style.size * 0.018).max(0.65))?)
                }
            };
            ink.paint(&mut draw, phase, brush.color);
            draw.gradient = gradient;
            self.outlines.push(draw);
        }
        self.faces.insert((line.record, cell.slot), face);
        Ok(())
    }

    pub(super) fn apply(self, draws: &mut Vec<Draw>) {
        if self.faces.is_empty() {
            return;
        }
        draws.retain_mut(|draw| {
            draw.lyric_cell
                .and_then(|(record, slot, _)| self.faces.get(&(record, slot)))
                .is_none_or(|face| face.apply(draw))
        });
        draws.extend(self.outlines);
    }
}
