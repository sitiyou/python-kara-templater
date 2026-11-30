//! Resolve count-in clocks and reserve body and reading space in the text flow.
mod columns;
pub(crate) mod reservation;
mod signal;
pub(crate) mod source;
mod text;
mod wipe;
use serde::{Deserialize, Serialize};
use serde_json::json;

type Point = [f64; 2];
type Rect = [f64; 4];
type Result<T> = std::result::Result<T, &'static str>;

fn thirds() -> Vec<f64> {
    vec![0., 1. / 3., 2. / 3., 1.]
}

#[derive(Clone, Deserialize)]
pub(crate) struct Clock {
    bpm: Option<f64>,
    lead: Option<f64>,
    duration: Option<f64>,
    #[serde(default = "thirds")]
    steps: Vec<f64>,
    // Number of flashes and their duration relative to the final fill.
    volume: Option<Point>,
    trigger: Option<f64>,
}
#[derive(Serialize)]
struct ClockPlan {
    lead: f64,
    duration: f64,
    lifetime: Option<Point>,
    steps: Option<Vec<f64>>,
}

impl Clock {
    fn plan(self) -> Result<ClockPlan> {
        if self.bpm.is_some_and(|b| b <= 0.) {
            return Err("cue BPM must be positive");
        }
        if self.steps.first() != Some(&0.)
            || self.steps.last() != Some(&1.)
            || self.steps.windows(2).any(|w| w[0] >= w[1])
        {
            return Err("cue steps must increase strictly from 0 to 1");
        }
        let duration = match (self.duration, self.bpm, self.volume) {
            (Some(duration), _, _) => duration,
            (_, None, _) => 1.,
            (_, Some(bpm), Some([count, ratio]))
                if count.fract() == 0. && count >= 0. && ratio >= 0. =>
            {
                (1. + count * ratio) * 60. / bpm
            }
            (_, Some(_), Some(_)) => return Err("invalid cue flash timing"),
            (_, Some(bpm), None) => {
                let ticks = (240_000. / bpm).round_ties_even();
                let ticks = if ticks >= 1800. {
                    (ticks / 2.).floor()
                } else {
                    ticks
                };
                if ticks == 0. {
                    return Err("cue BPM yields a step shorter than one millisecond");
                }
                ticks * (self.steps.len() - 1) as f64 / 1000.
            }
        };
        let lead = self
            .lead
            .unwrap_or(if self.bpm.is_some() { duration } else { 1. });
        if !duration.is_finite() || duration <= 0. || lead < 0. {
            return Err("cue lead must be finite and nonnegative and duration finite and positive");
        }
        let lifetime = self.trigger.map(|t| [t - lead, t - lead + duration]);
        if lifetime.is_some_and(|[a, b]| a < 0. || b <= a || !b.is_finite()) {
            return Err("lifetime requires 0 <= start < end");
        }
        let steps = lifetime.map(|[start, _]| {
            self.steps
                .iter()
                .map(|t| start + t * duration)
                .collect::<Vec<_>>()
        });
        Ok(ClockPlan {
            lead,
            duration,
            lifetime,
            steps,
        })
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

#[derive(Deserialize)]
#[serde(tag = "operation", rename_all = "lowercase")]
enum Request {
    Front(crate::front::Query),
    Clock(Clock),
    Bars(columns::Bars),
    Volume(columns::Volume),
    Signal(signal::Signal),
    Wipe(wipe::Wipe),
    Text(text::Input),
    Layout(Layout),
    Row(reservation::Row),
    Releases {
        lifetime: Point,
        reservations: Vec<[f64; 3]>,
    },
}

/// # Safety
/// The input spans len UTF-8 bytes. Free the status-prefixed result with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_cue_plan(ptr: *const u8, len: usize, out: *mut usize) -> *mut u8 {
    let result = serde_json::from_slice(std::slice::from_raw_parts(ptr, len))
        .map_err(|e| e.to_string())
        .and_then(|req| {
            match req {
                Request::Front(f) => f.evaluate(),
                Request::Clock(c) => c.plan().map(|p| json!(p)),
                Request::Bars(b) => b.plan().map(|p| json!(p)),
                Request::Volume(v) => v.plan().map(|p| json!(p)),
                Request::Signal(s) => s.plan().map(|p| json!(p)),
                Request::Wipe(w) => w.plan().map(|p| json!(p)),
                Request::Text(t) => t.plan().map(|p| json!(p)),
                Request::Layout(l) => l.plan().map(|p| json!(p)),
                Request::Row(row) => row.place().map(|p| json!(p)),
                Request::Releases {
                    lifetime,
                    reservations,
                } => reservation::releases(lifetime, &reservations).map(|p| json!(p)),
            }
            .map_err(str::to_owned)
        });
    crate::ass::response(result, &mut *out)
}
