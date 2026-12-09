//! Resolve display padding between lyrics that share screen space.
use crate::track_window::LineWindow;

pub(crate) struct PlacedLine {
    window: LineWindow,
    track_index: usize,
    row: Option<usize>,
    continuity_section: Option<usize>,
    left: f64,
    top: f64,
    right: f64,
    bottom: f64,
    gap: f64,
    display: [f64; 2],
    visibility: [f64; 2],
    corners: Option<Box<[[f64; 2]; 4]>>,
}

impl PlacedLine {
    pub(crate) fn new(
        window: LineWindow,
        track_index: usize,
        [left, top, w, h]: [f64; 4],
        gap: f64,
        display: [f64; 2],
    ) -> Self {
        Self {
            window,
            track_index,
            row: None,
            continuity_section: None,
            left,
            top,
            right: left + w,
            bottom: top + h,
            gap,
            display,
            visibility: [0., f64::INFINITY],
            corners: None,
        }
    }
    pub(crate) fn with_row(mut self, row: Option<usize>) -> Self {
        self.row = row;
        self
    }
    pub(crate) fn with_continuity_section(mut self, section: Option<usize>) -> Self {
        self.continuity_section = section;
        self
    }

    pub(crate) fn within(mut self, visibility: [f64; 2]) -> Option<Self> {
        let [start, stop] = visibility;
        let [first, last] = [self.display[0].max(start), self.display[1].min(stop)];
        if first >= last {
            return None;
        }
        self.visibility = visibility;
        if [first, last] != self.display {
            self.display = [first, last];
            let clip = |t: f64| t.clamp(first, last);
            self.window.singing = self.window.singing.map(clip);
            self.window.required_display = self.window.required_display.map(clip);
        }
        Some(self)
    }

    pub(crate) fn with_corners(mut self, corners: [[f64; 2]; 4]) -> Self {
        self.corners = Some(Box::new(corners));
        self
    }

    fn overlaps(&self, other: &Self) -> bool {
        self.visibility[0] < other.visibility[1]
            && other.visibility[0] < self.visibility[1]
            && ((self.track_index == other.track_index && self.row.is_some() && self.row == other.row)
                || self.intersects(other))
    }

    fn intersects(&self, other: &Self) -> bool {
        if self.left >= other.right
            || other.left >= self.right
            || self.top >= other.bottom
            || other.top >= self.bottom
        {
            return false;
        }
        if self.corners.is_none() && other.corners.is_none() {
            return true;
        }
        let quad = |line: &Self| {
            line.corners.as_ref().map_or(
                [
                    [line.left, line.top],
                    [line.right, line.top],
                    [line.left, line.bottom],
                    [line.right, line.bottom],
                ],
                |corners| **corners,
            )
        };
        let (a, b) = (quad(self), quad(other));
        // Parallel sides share a separating axis, so a parallelogram needs two.
        [a, b].iter().all(|shape| {
            (1..=2).all(|i| {
                let axis = [shape[0][1] - shape[i][1], shape[i][0] - shape[0][0]];
                let extent = |points: [[f64; 2]; 4]| {
                    points
                        .into_iter()
                        .map(|[x, y]| x * axis[0] + y * axis[1])
                        .fold([f64::INFINITY, f64::NEG_INFINITY], |[lo, hi], p| {
                            [lo.min(p), hi.max(p)]
                        })
                };
                let ([amin, amax], [bmin, bmax]) = (extent(a), extent(b));
                amin < bmax && bmin < amax
            })
        })
    }
}

fn fit_handoff(
    outgoing: &LineWindow,
    before: f64,
    incoming: &LineWindow,
    after: f64,
    gap: f64,
    continuous: bool,
) -> [f64; 2] {
    let left = outgoing.required_display[1];
    let right = incoming.required_display[0];
    if outgoing.transition_fit.adaptive() || incoming.transition_fit.adaptive() {
        let entry = incoming.singing[0] - incoming.transition_durations[0];
        if continuous && incoming.transition_fit.adaptive() {
            let cut = outgoing.fit_boundary(before, incoming);
            let end = before.min(cut);
            return [end, after.max(cut).max(right.min(entry).min(end + gap))];
        }
        let exit = outgoing.singing[1] + outgoing.transition_durations[1];
        let available = incoming.singing[0] - outgoing.singing[1];
        let motion = outgoing.transition_durations[1] + incoming.transition_durations[0];
        if available < motion && motion > 0. {
            let cut = outgoing.fit_boundary(before, incoming);
            return [before.min(cut), after.max(cut)];
        }
        let exit = left.max(exit);
        let entry = right.min(entry);
        if entry >= exit {
            let gap = gap.min(entry - exit);
            let end = exit.max(before.min(entry - gap));
            return [end, after.max(entry.min(end + gap))];
        }
        let cut = outgoing.fit_boundary(before, incoming);
        let end = before.min(cut);
        return [end, after.max(cut).max(entry.min(end + gap))];
    }
    let gap = gap.min(right - left);
    let end = left.max(before.min(after - gap));
    [end, after.max(right.min(end + gap))]
}

pub(crate) struct Handoff {
    pub conflict: bool,
    pub previous: usize,
    pub next: usize,
    pub times: [f64; 2],
}
#[derive(Clone, Copy)]
pub(crate) enum Scope {
    WithinRow,
    WithinTrack,
    BetweenTracks,
}

pub(crate) fn resolve(lines: &[PlacedLine], scope: Scope) -> Vec<Handoff> {
    let mut order: Vec<usize> = (0..lines.len()).collect();
    order.sort_by(|&i, &j| {
        let a = &lines[i];
        let b = &lines[j];
        a.window.singing[0]
            .total_cmp(&b.window.singing[0])
            .then(a.window.singing[1].total_cmp(&b.window.singing[1]))
            .then(a.track_index.cmp(&b.track_index))
    });
    let mut windows: Vec<_> = lines.iter().map(|line| line.display).collect();
    let maximum_gap = lines.iter().map(|line| line.gap).fold(0., f64::max);
    // Sorting by singing time does not sort the previews. Keep any older line
    // whose end can still meet even the earliest preview in the remaining suffix.
    let mut earliest_preview = vec![f64::INFINITY; order.len() + 1];
    for (index, &line) in order.iter().enumerate().rev() {
        earliest_preview[index] = windows[line][0].min(earliest_preview[index + 1]);
    }
    let mut active: Vec<usize> = Vec::new();
    let mut events = Vec::new();
    for (k, &i) in order.iter().enumerate() {
        active.retain(|&old| windows[old][1] + maximum_gap > earliest_preview[k]);
        let new = &lines[i];
        for &j in &active {
            let old = &lines[j];
            let same_track = old.track_index == new.track_index;
            let eligible = match scope {
                Scope::WithinRow => same_track && old.row.is_some() && old.row == new.row,
                Scope::WithinTrack => same_track,
                Scope::BetweenTracks => !same_track,
            };
            if !eligible || !old.overlaps(new) {
                continue;
            }
            let [start, before] = windows[j];
            let [after, end] = windows[i];
            let gap = old.gap.max(new.gap);
            if before + gap <= after || end <= start || before <= start || end <= after {
                continue;
            }
            let [old_start, old_end] = old.window.required_display;
            let [new_start, new_end] = new.window.required_display;
            let (conflict, times) = if old_end > new_start {
                let lo = old_start.max(new_start);
                let hi = old_end.min(new_end);
                if lo < hi {
                    (true, [lo, hi])
                } else if old_start == old_end {
                    // The group only shows a preview or tail of the older line.
                    (false, [before.min(new_start).max(start), after])
                } else {
                    (false, [before, after.max(old_end).min(end)])
                }
            } else {
                let continuous = same_track
                    && old.row.is_some()
                    && old.row == new.row
                    && old.continuity_section.is_some()
                    && old.continuity_section == new.continuity_section;
                let times = fit_handoff(&old.window, before, &new.window, after, gap, continuous);
                (
                    false,
                    [times[0].clamp(start, before), times[1].clamp(after, end)],
                )
            };
            if !conflict {
                let [tail, preview] = times;
                if tail == before && preview == after {
                    continue;
                }
                windows[j][1] = tail;
                windows[i][0] = preview;
            }
            events.push(Handoff {
                conflict,
                previous: j,
                next: i,
                times,
            });
        }
        active.push(i);
    }
    events
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::track_window::TransitionFit;

    #[test]
    fn exit_first_keeps_the_outgoing_fade_when_both_fades_do_not_fit() {
        let line = |singing, requested_display| LineWindow {
            singing,
            requested_display,
            required_display: singing,
            transition_durations: [0.8, 0.2],
            transition_fit: TransitionFit::ExitFirst,
        };
        let outgoing = line([1., 2.], [0.2, 2.2]);
        let incoming = line([2.86, 3.5], [2.06, 3.7]);
        assert_eq!(
            fit_handoff(&outgoing, 2.2, &incoming, 2.06, 0., false),
            [2.2, 2.2]
        );
    }

    #[test]
    fn an_early_preview_can_still_reach_an_older_line() {
        let line = |singing, display, x| {
            PlacedLine::new(
                LineWindow {
                    singing,
                    requested_display: display,
                    required_display: singing,
                    transition_durations: [0., 0.],
                    transition_fit: TransitionFit::Shrink,
                },
                0,
                [x, 0., 20., 20.],
                0.3,
                display,
            )
        };
        let lines = [
            line([1., 2.], [1., 2.8], 0.),
            line([3.5, 3.6], [3.2, 3.6], 100.),
            line([4., 5.], [2.5, 5.], 0.),
        ];
        let handoffs = resolve(&lines, Scope::WithinTrack);
        let [handoff] = handoffs.as_slice() else {
            panic!("expected one handoff")
        };
        assert_eq!((handoff.previous, handoff.next), (0, 2));
        assert!(!handoff.conflict);
        assert_eq!(handoff.times, [2.8, 2.8 + 0.3]);
    }

    #[test]
    fn rotated_boxes_with_overlapping_extents_can_still_be_separate() {
        let line = |track, offset| {
            PlacedLine::new(
                LineWindow {
                    singing: [1., 3.],
                    requested_display: [1., 3.],
                    required_display: [1., 3.],
                    transition_durations: [0., 0.],
                    transition_fit: TransitionFit::Shrink,
                },
                track,
                [0., offset, 20., 22.],
                0.,
                [1., 3.],
            )
            .with_corners([
                [0., offset],
                [20., 20. + offset],
                [0., 2. + offset],
                [20., 22. + offset],
            ])
        };
        assert!(resolve(&[line(0, 0.), line(1, 8.)], Scope::BetweenTracks).is_empty());
        assert!(resolve(&[line(0, 0.), line(1, 1.)], Scope::BetweenTracks)[0].conflict);
    }
}
