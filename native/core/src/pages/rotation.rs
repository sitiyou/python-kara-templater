//! Continuous row rotation with optional fixed spacing and per-row alignment.
use super::{Geometry, Line, PagePlacement, Placed, Region};
use crate::{lane_distances, schedule, Assignment, Occupant};
use serde::Deserialize;

#[derive(Default, Deserialize)]
#[serde(rename_all = "lowercase")]
enum Policy {
    #[default]
    Pages,
    Strict,
    Available,
}

#[derive(Clone, Copy, Default, Deserialize)]
#[serde(rename_all = "lowercase")]
enum Align {
    #[default]
    Left,
    Center,
    Right,
    Alternating,
}
impl Align {
    fn fraction(self, row: usize) -> f64 {
        match self {
            Self::Left => 0.,
            Self::Center => 0.5,
            Self::Right => 1.,
            Self::Alternating => (row % 2) as f64,
        }
    }
}
#[derive(Deserialize)]
#[serde(untagged)]
enum Alignment {
    Single(Align),
    Rows(Vec<Align>),
}
#[derive(Default, Deserialize)]
#[serde(rename_all = "camelCase")]
pub(super) struct Settings {
    #[serde(default)]
    policy: Policy,
    gap: Option<f64>,
    position: Option<[f64; 2]>,
    #[serde(default)]
    bottom_align_rows: bool,
    alignment: Option<Alignment>,
    #[serde(default)]
    pub(super) offsets: Vec<[f64; 2]>,
    reset_after: Option<f64>,
}
fn origin([x, y]: [f64; 2], width: f64, [l, t, w, f, dx, dy]: [f64; 6]) -> [f64; 2] {
    [x + (width - w) * f - l + dx, y - t + dy]
}

impl Settings {
    pub(super) fn pages(&self) -> bool {
        matches!(self.policy, Policy::Pages)
    }
    pub(super) fn validate(&self, rows: usize) -> Result<(), &'static str> {
        if rows == 0 || self.pages() && rows > 8 {
            return Err("invalid track rows");
        }
        if self.bottom_align_rows && self.pages() {
            return Err("bottomAlignRows requires continuous row rotation");
        }
        if self.gap.is_some_and(|g| g <= 0.) || self.reset_after.is_some_and(|s| s <= 0.) {
            return Err("layout needs positive gap and reset interval");
        }
        if matches!(&self.alignment, Some(Alignment::Rows(v)) if v.len()!=rows || v.iter().any(|a|matches!(a,Align::Alternating)))
        {
            return Err("provide one horizontal alignment per row");
        }
        if !self.offsets.is_empty() && self.offsets.len() != rows {
            return Err("provide one offset per row");
        }
        Ok(())
    }
    pub(super) fn place(
        &self,
        lines: &[Line],
        boxes: &[Geometry],
        region: &Region,
        rows: usize,
        reset_on_lead: bool,
        body: f64,
    ) -> Result<Vec<Placed>, (usize, usize)> {
        let mut assignments = vec![Assignment::default(); lines.len()];
        let failed = schedule(
            lines,
            &mut assignments,
            rows.min(lines.len() + 1),
            matches!(self.policy, Policy::Available),
            reset_on_lead,
            self.reset_after.unwrap_or(f64::INFINITY),
        );
        if failed > 0 {
            return Err((assignments[failed - 1].previous as usize, failed - 1));
        }
        let mut offsets = vec![0.; lines.len()];
        if let Some(gap) = self.gap {
            for (y, a) in offsets.iter_mut().zip(&assignments) {
                *y = a.row * gap;
            }
        } else {
            let occupants: Vec<_> = assignments
                .iter()
                .zip(boxes)
                .map(|(a, b)| Occupant {
                    slot: a.row,
                    start: a.start,
                    end: a.end,
                    extent: b.height,
                })
                .collect();
            lane_distances(&occupants, &mut offsets, body, body * 0.2);
        }
        let pos = self.position.unwrap_or([region.left, region.top]);
        let last_origin = if self.bottom_align_rows {
            self.gap.map_or_else(
                || offsets.iter().copied().fold(0., f64::max),
                |g| (rows - 1) as f64 * g,
            )
        } else {
            0.
        };
        Ok(assignments
            .iter()
            .zip(boxes)
            .zip(offsets)
            .map(|((a, b), dist)| {
                let row = a.row as usize;
                let factor = match &self.alignment {
                    None => 0.,
                    Some(Alignment::Single(align)) => align.fraction(row),
                    Some(Alignment::Rows(items)) => items[row].fraction(row),
                };
                let [dx, dy] = self.offsets.get(row).copied().unwrap_or_default();
                let [x, y] = origin(pos, region.width, [b.left, b.top, b.width, factor, dx, dy]);
                Placed {
                    x,
                    y: if self.bottom_align_rows {
                        y + region.height - b.height - last_origin + dist
                    } else {
                        y + dist
                    },
                    timing: PagePlacement {
                        page: 0.,
                        row: a.row,
                        start: a.start,
                        end: a.end,
                    },
                }
            })
            .collect())
    }
}
