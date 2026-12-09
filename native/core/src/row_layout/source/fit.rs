//! Fit a pair's horizontal balance and each row's distance from visible neighbors.
use super::{Align, Anchor, Layout, PositionedLyric, Region, RowReference};
use crate::parameters::Parameter;
use serde::Deserialize;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct RowFit {
    #[serde(default = "balanced")]
    balance: bool,
    clearance: Option<Parameter>,
}

fn balanced() -> bool {
    true
}

fn balance(first: &mut PositionedLyric, second: &mut PositionedLyric, layout: &Layout) {
    if !first.placement.auto_align || !second.placement.auto_align {
        return;
    }
    let Region(_, _, width, _) = first.placement.region;
    let inner = width - 2. * layout.side_margin(width);
    let width = |line: &PositionedLyric| {
        let full = line.event.measured.bounds[2];
        (full, line.event.cue_plan.lyric_width.unwrap_or(full))
    };
    let (first_full, first_body) = width(first);
    let (second_full, second_body) = width(second);
    let slack = inner - first_body - second_body + first.event.measured.em;
    for (line, extra) in [
        (first, first_full - first_body),
        (second, second_full - second_body),
    ] {
        let inset = (slack - extra.max(0.)).max(0.) / 2.;
        let direction = if line.placement.align == Align::Left {
            1.
        } else {
            -1.
        };
        line.position[0] += direction * inset;
    }
}

fn extent(line: &PositionedLyric, reference: &RowReference) -> f64 {
    match reference {
        RowReference::Baseline => {
            let [_, ascent, descent, ruby] = line.event.measured.row_metrics;
            ascent + descent + ruby
        }
        RowReference::Top => line.event.measured.bounds[3],
    }
}

fn distances(
    lines: &[PositionedLyric],
    target: &[usize],
    peers: &[usize],
    step: f64,
    gap: f64,
    reference: &RowReference,
) -> Vec<f64> {
    let mut cursor = 0;
    target
        .iter()
        .map(|&index| {
            let [first, last] = lines[index].display;
            while cursor < peers.len() && lines[peers[cursor]].display[1] <= first {
                cursor += 1;
            }
            peers[cursor..]
                .iter()
                .take_while(|&&peer| lines[peer].display[0] < last)
                .map(|&peer| extent(&lines[peer], reference) + gap)
                .reduce(f64::max)
                .unwrap_or(step)
        })
        .collect()
}

impl RowFit {
    pub(super) fn clearance(&self, layout: &Layout, em: f64) -> Result<f64, String> {
        if layout.row_step.is_some() && self.clearance.is_some() {
            return Err("row clearance cannot be set with a fixed row step".into());
        }
        let gap = self
            .clearance
            .as_ref()
            .map(|value| value.pixels(em, layout.height))
            .transpose()?
            .unwrap_or_else(|| layout.default_clearance());
        if !gap.is_finite() || gap < 0. {
            return Err("row clearance must be finite and nonnegative".into());
        }
        Ok(gap)
    }

    pub(super) fn place(&self, layout: &Layout, lines: &mut [PositionedLyric], em: f64, gap: f64) {
        let mut pending: Option<usize> = None;
        let mut rows = [Vec::new(), Vec::new()];
        for i in 0..lines.len() {
            let Some(row) = lines[i].placement.row else {
                continue;
            };
            rows[row].push(i);
            if let Some(before) = pending.filter(|&index| {
                lines[index].placement.row != Some(row)
                    && lines[index].placement.section == lines[i].placement.section
            }) {
                if self.balance {
                    let (previous, next) = lines.split_at_mut(i);
                    balance(&mut previous[before], &mut next[0], layout);
                }
                pending = None;
            } else {
                pending = Some(i);
            }
        }
        if layout.row_step.is_some() {
            return;
        }
        for row in &mut rows {
            row.sort_by(|&a, &b| lines[a].display[0].total_cmp(&lines[b].display[0]));
        }
        let body = match layout.row_reference {
            RowReference::Top => em,
            RowReference::Baseline => rows
                .iter()
                .flatten()
                .map(|&i| {
                    let [_, ascent, descent, _] = lines[i].event.measured.row_metrics;
                    ascent + descent
                })
                .fold(0., f64::max),
        };
        let step = body + gap;
        let [upper, lower] = rows;
        let below = distances(lines, &upper, &lower, step, gap, &layout.row_reference);
        let above = distances(lines, &lower, &upper, step, gap, &layout.row_reference);
        for (row, edges) in [(upper, below), (lower, above)].into_iter().enumerate() {
            for (i, distance) in edges.0.into_iter().zip(edges.1) {
                let line = &mut lines[i];
                let Region(_, top_edge, _, height) = line.placement.region;
                let margin = layout.row_margin(height);
                let top = top_edge + margin + if row == 1 { distance } else { 0. };
                let bottom = top_edge + height
                    - margin
                    - extent(line, &layout.row_reference)
                    - if row == 0 { distance } else { 0. };
                let y = match line.placement.anchor {
                    Anchor::Top => top,
                    Anchor::Center => (top + bottom) / 2.,
                    Anchor::Bottom => bottom,
                };
                let [baseline, ascent, _, ruby] = line.event.measured.row_metrics;
                line.position[1] = match layout.row_reference {
                    RowReference::Baseline => y + ruby + ascent - baseline,
                    RowReference::Top => y - line.event.measured.bounds[1],
                } + line.placement.offset[1];
            }
        }
    }
}
