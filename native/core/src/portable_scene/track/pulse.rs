//! Place Utopia's per-note attack and release on the glyph's own baseline.
use super::{wipe::Wipe, Error, Style, TrackLine};
use crate::ruby_layout::source::PlacedCell;
use crate::text_bounds::{
    arrival::{crossings, Arrival},
    measure, Cell,
};
use crate::timeline::Rate;
use crate::transitions::preset::{Playback, PlaybackSet};
use serde::Deserialize;

#[derive(Clone, Copy, Deserialize)]
#[serde(untagged)]
pub(super) enum Preset {
    Named(Named),
    Scale(Scale),
}

#[derive(Clone, Copy, Deserialize)]
#[serde(rename_all = "lowercase")]
pub(super) enum Named {
    Utopia,
    Zoom,
}

#[derive(Clone, Copy, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub(super) struct Scale {
    peak: f64,
    peak_at: f64,
}

impl Preset {
    pub(super) fn is_zoom(self) -> bool {
        matches!(self, Self::Named(Named::Zoom))
    }

    pub(super) fn validate(self) -> Result<(), Error> {
        let Self::Scale(scale) = self else {
            return Ok(());
        };
        if !(scale.peak.is_finite() && scale.peak > 0. && 0. < scale.peak_at && scale.peak_at < 1.)
        {
            return Err("scale pulse requires a positive peak and a peakAt between 0 and 1".into());
        }
        Ok(())
    }
}

fn notes(
    rules: &mut PlaybackSet,
    cell: &PlacedCell,
    style: &Style,
    spans: &[[f64; 2]],
    wipe: &Wipe,
) {
    let Some(preset) = wipe.pulse else { return };
    let zoom = preset.is_zoom();
    let timings = if let Preset::Scale(scale) = preset {
        spans
            .iter()
            .map(|&[start, end]| [start, end - start, scale.peak_at])
            .collect()
    } else {
        crate::unit_timing::pulses::plan(spans, zoom)
    };
    for [first, duration, parameter] in timings {
        let start = rules.pulse_resume.map_or(first, |t| t.max(first));
        let stop = rules
            .pulse_end
            .map_or(first + duration, |t| t.min(first + duration));
        if start >= stop || !zoom && parameter == 0. {
            continue;
        }
        let (effect, parameters, rate) = if zoom {
            let pivot = cell.local_center(style);
            (
                "ZoomPulse",
                vec![
                    pivot[0],
                    pivot[1],
                    0.,
                    0.,
                    1.,
                    1.,
                    0.,
                    1.,
                    parameter,
                    duration,
                    f64::from(wipe.curve_level.max(1)),
                ],
                Rate::Linear,
            )
        } else if let Preset::Scale(scale) = preset {
            let pivot = cell.local_center(style);
            (
                "ScalePulse",
                vec![pivot[0], pivot[1], scale.peak, parameter],
                Rate::Smooth,
            )
        } else {
            (
                "ScalePulse",
                vec![
                    cell.baseline_pivot[0],
                    cell.baseline_pivot[1],
                    1.15,
                    parameter,
                ],
                Rate::Linear,
            )
        };
        rules.push(
            cell.slot,
            Playback {
                effect,
                start,
                duration: stop - start,
                progress: [(start - first) / duration, (stop - start) / duration],
                parameters,
                rate,
                pivot: None,
            },
        );
    }
}

pub(super) fn schedule(
    wipe: &Wipe,
    line: &mut TrackLine,
    rtl: bool,
    studio: bool,
    body_style: &Style,
    ruby_style: &Style,
) -> Result<(), Error> {
    let layout = &line.layout;
    let cells = layout.body.measured();
    let ordered = Cell::ordered(&cells);
    let length = layout.body.text.chars().count();
    let mut first = 0;
    for (unit, clock) in layout.clocks.iter().enumerate() {
        let stop = first
            + layout.body.cells[first..]
                .iter()
                .take_while(|c| c.unit == Some(unit))
                .count();
        let glyphs = &layout.body.cells[first..stop];
        if layout.has_reading(unit) && !glyphs.is_empty() {
            let [a, b] = layout.range(unit);
            let [_, x, _, w, _] = measure(
                Cell::measurement_slice(&cells, [a as f64, b as f64], ordered),
                [a as f64, b as f64, 0., 0., 0., 0., 0., 0.],
                length,
                studio,
                rtl,
            );
            let arrival = Arrival {
                ordered,
                cells: &cells,
                length,
                siblings: first..stop,
                host: [x, w],
                drawing: [x, w],
                automatic: true,
                studio,
                rtl,
            };
            let passes = wipe.parts(clock);
            let round_size = if clock.timing.len() > 1 {
                1
            } else {
                passes.len().max(1)
            };
            for (index, cell) in glyphs.iter().enumerate() {
                let Some(region) = arrival.region(first + index)? else {
                    continue;
                };
                let mut spans = Vec::new();
                for round in passes.chunks(round_size) {
                    let oriented = round.iter().map(|&[start, end, a, b]| {
                        let [a, b] = if wipe.reverse {
                            [1. - a, 1. - b]
                        } else {
                            [a, b]
                        };
                        [start, end, x + w * a, x + w * b]
                    });
                    if let [Some(start), _, Some(end)] = crossings(region, oriented) {
                        spans.push([start, end]);
                    }
                }
                notes(&mut line.transitions, cell, body_style, &spans, wipe);
            }
        } else {
            for c in glyphs {
                let spans: Vec<_> = clock
                    .timing
                    .iter()
                    .copied()
                    .filter(|s| s[0] < s[1])
                    .collect();
                notes(&mut line.transitions, c, body_style, &spans, wipe);
            }
        }
        first = stop;
    }
    for row in &layout.readings {
        for c in &row.row.cells {
            if let Some(span) = c.timing.filter(|s| s[0] < s[1]) {
                notes(&mut line.transitions, c, ruby_style, &[span], wipe);
            }
        }
    }
    Ok(())
}
