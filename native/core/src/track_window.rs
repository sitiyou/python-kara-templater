//! Plan a lyric line's requested and required occupancy before lane allocation.
mod visuals;
use serde::Deserialize;
use serde_json::{json, Value};
type Span = [f64; 2];

#[derive(Clone, Copy, Deserialize)]
#[serde(untagged)]
enum Anchor {
    Absolute(f64),
    Display(Edge),
}
#[derive(Clone, Copy, Deserialize)]
#[serde(rename_all = "lowercase")]
enum Edge {
    Enter,
    Exit,
}

// anchor, duration, offset, cue, flexible
type Rule = (Anchor, f64, f64, bool, bool);

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Request {
    source: Span,
    timing: Span,
    #[serde(default = "default_preview")]
    preview: f64,
    tail: Option<f64>,
    #[serde(default)]
    rules: Vec<Rule>,
    #[serde(default)]
    scheduled: Vec<Rule>,
    #[serde(default)]
    cues: Vec<Span>,
    #[serde(default)]
    optional: Vec<Span>,
    #[serde(default)]
    required: Vec<Span>,
    #[serde(default)]
    visuals: Vec<visuals::Visual>,
    authored: Option<Span>,
    #[serde(default)]
    flexible_end: f64,
}

fn default_preview() -> f64 {
    5.
}

fn union([a, b]: Span, [c, d]: Span) -> Span {
    [a.min(c), b.max(d)]
}

fn lifetime(s: Span) -> Result<Span, &'static str> {
    if s[0] < 0. || s[1] <= s[0] || !s.iter().all(|t| t.is_finite()) {
        return Err("lifetime requires 0 <= start < end");
    }
    Ok(s)
}

#[derive(Default)]
struct Windows {
    display: Span,
    reserved: Option<Span>,
    enter: f64,
    exit: f64,
}

impl Windows {
    fn reserve(&mut self, s: Span) {
        self.reserved = Some(self.reserved.map_or(s, |old| union(old, s)));
        self.display = union(self.display, s);
    }

    fn animations(
        &mut self,
        rules: &[Rule],
        timing: Span,
        hold: f64,
        scheduled: bool,
    ) -> Result<(), &'static str> {
        let mut absolute = None;
        let mut rigid = None;
        for &(at, duration, offset, cue, flexible) in rules {
            if duration <= 0. {
                return Err("lyric animation duration must be positive");
            }
            match at {
                Anchor::Absolute(t) => {
                    let s = [t + offset, t + offset + duration];
                    absolute = Some(absolute.map_or(s, |old| union(old, s)));
                    if !scheduled || !flexible {
                        rigid = Some(rigid.map_or(s, |old| union(old, s)));
                    }
                }
                Anchor::Display(_) if cue => (),
                Anchor::Display(Edge::Enter) => {
                    if offset < 0. {
                        return Err("enter animation offset cannot precede display start");
                    }
                    self.enter = self.enter.max(offset + duration);
                }
                Anchor::Display(Edge::Exit) => {
                    if offset > 0. {
                        return Err("exit animation offset cannot follow display end");
                    }
                    self.exit = self.exit.max(duration - offset);
                }
            }
        }
        self.display = union(
            self.display,
            [
                (timing[0] - self.enter).max(0.),
                timing[1] + (hold + self.exit),
            ],
        );
        if let Some(s) = absolute {
            self.display = union(self.display, lifetime(s)?);
        }
        if let Some(s) = rigid {
            self.reserve(lifetime(s)?);
        }
        Ok(())
    }
}

pub(crate) fn padded(
    source: Span,
    timing: Span,
    preview: f64,
    tail: Option<f64>,
) -> Result<Span, &'static str> {
    lifetime(source)?;
    if timing[1] < timing[0] || preview < 0. || tail.is_some_and(|v| v < 0.) {
        return Err("invalid track timing or padding");
    }
    let [first, last] = timing;
    lifetime([
        (source[0].min(first) - preview).max(0.),
        tail.map_or(source[1].max(last + 1.), |tail| source[1].max(last) + tail),
    ])
}

/// Fractions of the desired entrance and exit that fit the allocated row.
pub(crate) fn transition_fit(timing: Span, display: Span, durations: Span, adaptive: bool) -> Span {
    let room = [timing[0] - display[0], display[1] - timing[1]];
    std::array::from_fn(|i| {
        if adaptive && durations[i] > 0. {
            (room[i] / durations[i]).clamp(0., 1.)
        } else {
            1.
        }
    })
}

/// # Safety
/// out points to two writable doubles.
#[no_mangle]
pub unsafe extern "C" fn kara_transition_fit(
    first: f64,
    last: f64,
    start: f64,
    stop: f64,
    enter: f64,
    exit: f64,
    adaptive: u32,
    out: *mut Span,
) -> i32 {
    if ![first, last, start, stop, enter, exit]
        .iter()
        .all(|v| v.is_finite())
        || last < first
        || start < 0.
        || stop <= start
        || enter < 0.
        || exit < 0.
    {
        return -1;
    }
    *out = transition_fit([first, last], [start, stop], [enter, exit], adaptive != 0);
    0
}

fn plan(r: Request) -> Result<Value, &'static str> {
    let base = padded(r.source, r.timing, r.preview, r.tail)?;
    let hold = if r.tail.is_none() { 0.2 } else { 0. };
    let mut w = Windows {
        display: base,
        ..Default::default()
    };
    w.animations(&r.rules, r.timing, hold, false)?;
    if let Some(cues) = r.cues.into_iter().reduce(union) {
        w.reserve(lifetime(union(w.reserved.unwrap_or(r.timing), cues))?);
    }
    if !r.scheduled.is_empty() {
        w.animations(&r.scheduled, r.timing, hold, true)?;
    }
    if let Some(optional) = r.optional.into_iter().reduce(union) {
        w.display = union(w.display, optional);
    }
    let visual = visuals::required(&r.visuals, r.authored.unwrap_or(base))?;
    let mut required = r.required.into_iter().chain(visual).reduce(union);
    if let Some([_, end]) = r.authored {
        if end > w.display[1].max(r.flexible_end) {
            let extra = [w.display[1], end];
            required = Some(required.map_or(extra, |s| union(s, extra)));
        }
    }
    if let Some(s) = required {
        w.reserve(lifetime(s)?);
    }
    if let Some(s) = r.authored {
        w.display = union(w.display, s);
    }
    Ok(
        json!({"base":base,"display":lifetime(w.display)?,"reserved":w.reserved,
              "entrance":w.enter,"exit":w.exit}),
    )
}

/// # Safety
/// ptr spans len UTF-8 JSON bytes and out is writable. Free the status-prefixed
/// result with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_track_window(ptr: *const u8, len: usize, out: *mut usize) -> *mut u8 {
    let result = serde_json::from_slice(std::slice::from_raw_parts(ptr, len))
        .map_err(|e| e.to_string())
        .and_then(|r| plan(r).map_err(str::to_owned));
    super::ass::response(result, &mut *out)
}

/// Resolve the intervals occupied by painted targets, retaining declaration order
/// for the Python Scene's inspectable required_display list.
pub(crate) fn highlight_windows(targets: &[[f64; 2]], passes: &[[f64; 4]]) -> Vec<[f64; 2]> {
    use std::collections::{HashMap, HashSet};
    let mut by_unit: HashMap<usize, Vec<_>> = HashMap::new();
    for &[unit, start, end, shoulder] in passes {
        if end > start {
            by_unit
                .entry(unit as usize)
                .or_default()
                .push((start, end, shoulder));
        }
    }
    let mut seen = HashSet::new();
    let mut offsets = HashSet::new();
    let mut out = Vec::new();
    for &[unit, delay] in targets {
        let unit = unit as usize;
        if !offsets.insert((unit, delay.to_bits())) {
            continue;
        }
        if let Some(passes) = by_unit.get(&unit) {
            for &(start, end, shoulder) in passes {
                let span = [(start + delay - shoulder).max(0.), end + delay + shoulder];
                if seen.insert(span.map(f64::to_bits)) {
                    out.push(span);
                }
            }
        }
    }
    out
}

/// # Safety
/// Target and pass arrays span n and m aligned records. Free returned f64 pairs
/// with kara_free_bytes using the returned byte size.
#[no_mangle]
pub unsafe extern "C" fn kara_highlight_windows(
    targets: *const [f64; 2],
    n: usize,
    passes: *const [f64; 4],
    m: usize,
    size: *mut usize,
) -> *mut u8 {
    let targets = if n == 0 {
        &[]
    } else {
        std::slice::from_raw_parts(targets, n)
    };
    let passes = if m == 0 {
        &[]
    } else {
        std::slice::from_raw_parts(passes, m)
    };
    let bytes: Vec<_> = highlight_windows(targets, passes)
        .into_iter()
        .flatten()
        .flat_map(f64::to_le_bytes)
        .collect();
    *size = bytes.len();
    Box::into_raw(bytes.into_boxed_slice()) as *mut u8
}
