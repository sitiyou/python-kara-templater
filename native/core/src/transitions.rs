//! Schedule built-in karaoke transitions against the body and reading clocks.
mod motion;
pub(crate) mod ornament;
pub(crate) mod preset;
pub(crate) mod scatter;
mod slide;
use crate::bindings::Anchor;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::HashMap;

fn character(kind: &str) -> bool {
    matches!(kind, "char_fade" | "char_drip" | "spin_flip")
}

/// Studio's preset staggers use whole milliseconds. Individual glyphs use the
/// full fractional spread within their own body or reading row.
struct Stagger {
    spread: f64,
    step: f64,
}
impl Stagger {
    fn new(spread: f64, body: usize) -> Self {
        let intervals = body.saturating_sub(1).max(1) as f64;
        Self {
            spread,
            step: ((spread * 1000.).round_ties_even() / intervals).floor() / 1000.,
        }
    }

    fn offset(&self, ordinal: usize, count: usize, back: bool, individual: bool) -> f64 {
        let phase = ordinal as f64 + if back { 1. - count as f64 } else { 0. };
        if individual {
            phase / count.saturating_sub(1).max(1) as f64 * self.spread
        } else {
            phase * self.step
        }
    }
}

fn line_motion(kind: &str) -> bool {
    matches!(kind, "fade" | "slide_in" | "slide_out" | "rise")
}

fn window(kind: &str, seconds: f64, entering: bool) -> Result<f64, &'static str> {
    let supported = match kind {
        "slide_in" | "tilt_pop" | "tracking_in" | "wave_in" | "stretch_in" | "glow_in"
        | "assemble_in" => entering,
        "slide_out" | "scatter_out" | "converge_out" | "stretch_out" | "glow_out"
        | "dissolve_out" => !entering,
        "none" | "utopia" | "rise" | "fade" | "sparkle" | "ripple" | "note" | "petal" | "snow"
        | "snow_solid" => true,
        k => character(k),
    };
    if !supported || seconds < 0. {
        return Err("invalid karaoke transition kind or duration");
    }
    Ok(if kind == "none" || seconds == 0. {
        0.
    } else if matches!(kind, "utopia" | "tilt_pop") {
        if entering {
            0.70
        } else {
            0.75
        }
    } else if character(kind) {
        0.60
    } else if line_motion(kind) {
        seconds
    } else {
        seconds.clamp(0.12, 3.)
    })
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Clock {
    entry: String,
    exit: String,
    entry_duration: f64,
    exit_duration: f64,
    #[serde(default)]
    zoom: bool,
    timing: Option<[f64; 2]>,
}

fn durations(c: &Clock) -> Result<[f64; 3], &'static str> {
    let mut entry = window(&c.entry, c.entry_duration, true)?;
    let exit = window(&c.exit, c.exit_duration, false)?;
    if let Some([first, last]) = c.timing {
        entry = if first > 0. && character(&c.entry) {
            if exit > 0. {
                entry.min(last)
            } else {
                entry
            }
        } else {
            entry.min(first)
        };
    }
    Ok([entry, exit, if c.zoom { 0.30 } else { 0. }])
}

fn clock(c: Clock) -> Result<Value, &'static str> {
    Ok(json!(durations(&c)?))
}

// Reading flag, body host ordinal, lyric unit, latest delayed note end, visible ink text.
type Glyph = (bool, usize, Option<usize>, Option<f64>, bool);

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Request {
    // Effective windows after preroll, as returned by the clock.
    entry: (String, f64, bool),
    exit: (String, f64, bool),
    first: f64,
    display: [f64; 2],
    stagger: f64,
    #[serde(default)]
    release: f64,
    #[serde(default)]
    adaptive: bool,
    glyphs: Vec<Glyph>,
    geometry: Option<motion::Line>,
}

// Target index (-1 for line), side, hidden lead-in, anchor, duration, offset,
// body host override, independent pivot, shared reading edges, fit-end policy.
#[derive(Serialize)]
struct Binding(
    i64,
    bool,
    bool,
    Anchor,
    f64,
    f64,
    Option<usize>,
    bool,
    bool,
    Option<&'static str>,
);

impl Request {
    fn departures(&self, duration: f64, out: &mut Vec<Binding>) {
        let mut groups: HashMap<usize, Option<f64>> = self
            .glyphs
            .iter()
            .filter(|g| g.0)
            .filter_map(|g| g.2.map(|u| (u, None)))
            .collect();
        let last = self
            .glyphs
            .iter()
            .filter(|g| !g.0)
            .filter_map(|g| g.3)
            .reduce(f64::max)
            .unwrap_or(self.display[1]);
        let tail = (self.display[1] - last - duration).max(0.);
        let mut following = None;
        let mut departures = vec![None; self.glyphs.len()];
        for (idx, &(reading, _, unit, done, visible)) in self.glyphs.iter().enumerate().rev() {
            let Some(done) = done else { continue };
            if reading {
                continue;
            }
            let mut at = following
                .filter(|&t| t >= done)
                .unwrap_or(done + tail)
                .max(done + self.release);
            if let Some(group) = unit.and_then(|u| groups.get_mut(&u)) {
                at = *group.get_or_insert(at);
            }
            departures[idx] = Some(at);
            if visible {
                following = Some(done);
            }
        }
        for (idx, g) in self.glyphs.iter().enumerate() {
            let at = if g.0 {
                g.2.and_then(|u| *groups.get(&u)?)
            } else {
                departures[idx]
            };
            if let Some(t) = at {
                let fit = self.adaptive && (t + duration - self.display[1]).abs() < 1e-8;
                let at = if fit {
                    Anchor::Display("exit")
                } else {
                    Anchor::Time(t)
                };
                out.push(Binding(
                    idx as i64,
                    false,
                    false,
                    at,
                    duration,
                    0.,
                    None,
                    false,
                    false,
                    (!fit).then_some("display"),
                ));
            }
        }
    }

    fn bindings(&self) -> Result<Vec<Binding>, &'static str> {
        let mut out = Vec::new();
        let body = self.glyphs.iter().filter(|g| !g.0).count();
        let readings = self.glyphs.len() - body;
        if self.glyphs.iter().any(|g| g.1 >= body) || !(0. ..1.).contains(&self.stagger) {
            return Err("invalid body host or stagger");
        }
        for (entering, (kind, total, individual)) in [(true, &self.entry), (false, &self.exit)] {
            let kind = kind.as_str();
            window(kind, *total, entering)?;
            if kind == "none" || *total == 0. {
                continue;
            }
            if !individual && !entering && kind == "utopia" {
                self.departures(*total, &mut out);
                continue;
            }
            let at = if entering && self.first < *total {
                Anchor::Time(self.display[0])
            } else if entering {
                Anchor::Display("enter")
            } else {
                Anchor::Display("exit")
            };
            if !individual && line_motion(kind) {
                out.push(Binding(
                    -1, entering, false, at, *total, 0., None, false, false, None,
                ));
                continue;
            }
            let spread = total
                * if matches!(kind, "utopia" | "tilt_pop") {
                    2. / 7.
                } else {
                    self.stagger
                };
            let back = !entering && character(kind);
            let stagger = Stagger::new(spread, body);
            let host_motion = !individual
                && matches!(
                    kind,
                    "tracking_in" | "wave_in" | "scatter_out" | "converge_out"
                );
            let mut reading_index = 0;
            for (index, &(reading, host, ..)) in self.glyphs.iter().enumerate() {
                let (ordinal, count) = if *individual && reading {
                    (reading_index, readings)
                } else {
                    (host, body)
                };
                let mut offset = if !individual && matches!(kind, "glow_in" | "glow_out") {
                    0.
                } else {
                    stagger.offset(ordinal, count, back, *individual)
                };
                if !entering && !back {
                    offset -= spread
                }
                if entering && offset > 0. {
                    out.push(Binding(
                        index as i64,
                        true,
                        true,
                        at,
                        offset,
                        0.,
                        None,
                        false,
                        false,
                        None,
                    ));
                }
                out.push(Binding(
                    index as i64,
                    entering,
                    false,
                    at,
                    total - spread,
                    offset,
                    host_motion.then_some(host),
                    *individual,
                    !individual && reading,
                    None,
                ));
                reading_index += usize::from(reading);
            }
        }
        Ok(out)
    }
}

#[derive(Deserialize)]
#[serde(untagged)]
enum Input {
    Row { ornaments: ornament::Row },
    Ornament(ornament::Request),
    Plan(Request),
    Clock(Clock),
}

/// # Safety
/// Input contains len JSON bytes; out is writable. Free the returned status-prefixed bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_transitions(ptr: *const u8, len: usize, out: *mut usize) -> *mut u8 {
    let result = serde_json::from_slice(std::slice::from_raw_parts(ptr, len))
        .map_err(|e| e.to_string())
        .and_then(|input| {
            match input {
                Input::Row { ornaments } => ornaments.plan(),
                Input::Ornament(r) => r.resolve(),
                Input::Plan(r) => r.bindings().and_then(|bindings| match &r.geometry {
                    Some(line) => line
                        .motions(&r, &bindings)
                        .map(|motions| json!(bindings.iter().zip(motions).collect::<Vec<_>>())),
                    None => Ok(json!(bindings)),
                }),
                Input::Clock(c) => clock(c),
            }
            .map_err(str::to_owned)
        });
    super::ass::response(result, &mut *out)
}
