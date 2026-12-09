//! Resolve count-in clocks and reserve body and reading space in the text flow.
mod columns;
pub(crate) mod reservation;
mod signal;
pub(crate) mod source;
mod text;
mod wipe;
use serde::{Deserialize, Serialize};

type Point = [f64; 2];
type Rect = [f64; 4];
type Result<T> = std::result::Result<T, &'static str>;

fn default_size_ratio() -> f64 {
    1.0
}

fn three_steps() -> usize {
    3
}
fn one_second() -> f64 {
    1.0
}

#[derive(Clone, Deserialize)]
#[serde(rename_all = "camelCase")]
struct Clock {
    #[serde(default = "three_steps")]
    steps: usize,
    #[serde(default = "one_second")]
    step_duration_hint: f64,
    #[serde(default)]
    end_offset: f64,
}

struct ClockPlan {
    lifetime: Point,
    steps: Vec<f64>,
}

impl Clock {
    fn plan(
        &self,
        bpm: Option<f64>,
        trigger: f64,
        available_from: f64,
    ) -> Result<Option<ClockPlan>> {
        let count = self.steps;
        let hint = self.step_duration_hint;
        if count == 0 || !hint.is_finite() || hint <= 0. {
            return Err("cue steps and step_duration_hint must be positive");
        }
        let trigger = trigger + self.end_offset;
        if !trigger.is_finite() {
            return Err("cue end time must be finite");
        }
        let step = if let Some(bpm) = bpm {
            if !bpm.is_finite() || bpm <= 0. {
                return Err("cue BPM must be positive");
            }
            let beat = 60. / bpm;
            // Scaling by powers of two keeps fractional beats without rounding to milliseconds.
            if !beat.is_finite() {
                return Err("invalid cue beat duration");
            }
            let mut lower = beat;
            while lower > hint {
                lower *= 0.5;
            }
            while lower * 2. <= hint {
                lower *= 2.;
            }
            if hint - lower <= lower * 2. - hint {
                lower
            } else {
                lower * 2.
            }
        } else {
            hint
        };
        let duration = step * count as f64;
        if !duration.is_finite() || duration <= 0. {
            return Err("invalid cue duration");
        }
        // Allow one rounding unit when decimal inputs describe an exact fit.
        let required_end = available_from + duration;
        if trigger < required_end.next_down() {
            return Ok(None);
        }
        let start = (trigger - duration).max(available_from);
        let mut boundaries = Vec::new();
        boundaries
            .try_reserve_exact(count.checked_add(1).ok_or("too many cue steps")?)
            .map_err(|_| "too many cue steps")?;
        boundaries.extend((0..count).map(|i| start + i as f64 * step));
        boundaries.push(trigger);
        Ok(Some(ClockPlan {
            lifetime: [start, trigger],
            steps: boundaries,
        }))
    }
}

#[derive(Deserialize)]
struct Host {
    start: usize,
    end: usize,
    bounds: Rect,
    ink: Option<Rect>,
}
#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Slot {
    offset: usize,
    size: Point,
    gap: f64,
    ink_center_y: Option<f64>,
    position: Option<Point>,
}
#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Layout {
    bounds: Rect,
    length: usize,
    glyphs: Vec<Host>,
    cues: Vec<Slot>,
    #[serde(default)]
    readings: Vec<[usize; 2]>,
    #[serde(default)]
    vertical: bool,
    #[serde(default)]
    right_to_left: bool,
}

type Adjustment = (Point, Vec<(usize, f64)>);
#[derive(Serialize)]
struct LayoutPlan {
    positions: Vec<Point>,
    body: Vec<Adjustment>,
    readings: Vec<Adjustment>,
}

impl Layout {
    fn plan(self) -> Result<LayoutPlan> {
        let mut order: Vec<usize> = (0..self.cues.len()).collect();
        order.sort_by_key(|&i| self.cues[i].offset);
        let sign = if self.right_to_left && !self.vertical {
            -1.
        } else {
            1.
        };
        let shift = |advance: f64| {
            if self.vertical {
                [0., advance]
            } else {
                [sign * advance, 0.]
            }
        };
        let mut reservations = Vec::new();
        let mut positions = vec![[0.; 2]; self.cues.len()];
        let mut total = 0.;
        for i in order {
            let slot = &self.cues[i];
            let [w, h] = slot.size;
            if w < 0. || h < 0. || slot.gap < 0. {
                return Err("invalid cue dimensions or gap");
            }
            if slot.offset != 0
                && slot.offset != self.length
                && !self
                    .glyphs
                    .iter()
                    .any(|g| g.start == slot.offset || g.end == slot.offset)
            {
                return Err("cue anchor splits a cluster or is outside the text");
            }
            if let Some(p) = slot.position {
                positions[i] = p;
                continue;
            }
            let host = self
                .glyphs
                .iter()
                .find(|h| h.start == slot.offset)
                .or_else(|| self.glyphs.last());
            let at_end = host.is_none_or(|h| h.end == slot.offset);
            let [x, y, width, height] = host.map_or(self.bounds, |h| h.bounds);
            let [px, py] = if self.vertical {
                [
                    x + width / 2. - w / 2.,
                    y + if at_end { height } else { 0. },
                ]
            } else {
                let ink = host.and_then(|h| h.ink).unwrap_or([x, y, width, height]);
                let edge = if self.right_to_left != at_end {
                    x + width
                } else {
                    x
                };
                [
                    edge - if self.right_to_left { w } else { 0. },
                    ink[1] + ink[3] / 2. - slot.ink_center_y.unwrap_or(h / 2.),
                ]
            };
            let [dx, dy] = shift(total);
            positions[i] = [px + dx, py + dy];
            let extent = (if self.vertical { h } else { w }) + slot.gap;
            reservations.push((i, slot.offset, extent));
            total += extent;
        }
        let adjustment = |start: usize, end: usize| {
            let mut amount = 0.;
            let mut refs = Vec::new();
            for &(i, offset, extent) in &reservations {
                let weight = if offset <= start {
                    1.
                } else if offset < end {
                    0.5
                } else {
                    continue;
                };
                amount += extent * weight;
                refs.push((i, weight));
            }
            (shift(amount), refs)
        };
        let body: Vec<_> = self
            .glyphs
            .iter()
            .map(|g| adjustment(g.start, g.start))
            .collect();
        let readings: Vec<_> = self
            .readings
            .into_iter()
            .map(|[a, b]| adjustment(a, b))
            .collect();
        Ok(LayoutPlan {
            positions,
            body,
            readings,
        })
    }
}
