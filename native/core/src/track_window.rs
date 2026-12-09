//! Plan a lyric line's requested and required occupancy before lane allocation.
use serde::Deserialize;

type Span = [f64; 2];

#[derive(Clone, Copy, Default, PartialEq, Eq, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum TransitionFit {
    #[default]
    Shrink,
    ExitFirst,
    Preserve,
}

impl TransitionFit {
    pub(crate) fn adaptive(self) -> bool {
        self != Self::Preserve
    }
}

#[derive(Clone, Copy)]
pub(crate) struct LineWindow {
    pub singing: Span,
    pub requested_display: Span,
    pub required_display: Span,
    pub transition_durations: Span,
    pub transition_fit: TransitionFit,
}

impl LineWindow {
    pub(crate) fn fit_boundary(&self, visible_end: f64, next: &Self) -> f64 {
        let outgoing_end = self.singing[1];
        let incoming_start = next.singing[0];
        let gap = incoming_start - outgoing_end;
        let exit = self.transition_durations[1];
        let entrance = next.transition_durations[0];
        let motion = exit + entrance;
        let desired = if gap < motion && motion > 0. {
            if self.transition_fit == TransitionFit::ExitFirst
                || next.transition_fit == TransitionFit::ExitFirst
            {
                outgoing_end + exit.min(gap.max(0.))
            } else {
                outgoing_end + gap * exit / motion
            }
        } else {
            visible_end.min(incoming_start - entrance)
        };
        self.required_display[1].max(next.required_display[0].min(desired))
    }
}

fn lifetime([start, end]: Span) -> Result<Span, &'static str> {
    if !start.is_finite() || !end.is_finite() || start < 0. || end <= start {
        return Err("invalid track timing interval");
    }
    Ok([start, end])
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

/// Resolve the intervals occupied by painted targets.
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
