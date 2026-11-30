//! Resolve the optional display padding between intersecting lyric tracks.
use super::Line;
use std::slice;

#[repr(C)]
pub struct PlacedLine {
    line: Line,
    track: f64,
    source: f64,
    left: f64,
    top: f64,
    right: f64,
    bottom: f64,
    gap: f64,
    start: f64,
    end: f64,
}

impl PlacedLine {
    pub(crate) fn new(
        line: Line,
        track: usize,
        source: usize,
        [left, top, w, h]: [f64; 4],
        gap: f64,
        [start, end]: [f64; 2],
    ) -> Self {
        Self {
            line,
            track: track as f64,
            source: source as f64,
            left,
            top,
            right: left + w,
            bottom: top + h,
            gap,
            start,
            end,
        }
    }
    fn overlaps(&self, other: &Self) -> bool {
        self.track != other.track
            && self.source != other.source
            && self.left < other.right
            && other.left < self.right
            && self.top < other.bottom
            && other.top < self.bottom
    }
}

fn handoff(old: &Line, before: f64, new: &Line, after: f64, gap: f64) -> (f64, f64) {
    let left = old.required_end;
    let right = new.required_start;
    if old.adaptive != 0. || new.adaptive != 0. {
        let available = new.start - old.end;
        let motion = old.exit + new.entrance;
        if available < motion && motion > 0. {
            let cut = old.adaptive_boundary(before, new);
            return (before.min(cut), after.max(cut));
        }
        let exit = left.max(old.end + old.exit);
        let entry = right.min(new.start - new.entrance);
        if entry >= exit {
            let gap = gap.min(entry - exit);
            let end = exit.max(before.min(entry - gap));
            return (end, after.max(entry.min(end + gap)));
        }
        let cut = old.adaptive_boundary(before, new);
        let end = before.min(cut);
        return (
            end,
            after
                .max(cut)
                .max(right.min(new.start - new.entrance).min(end + gap)),
        );
    }
    let gap = gap.min(right - left);
    let end = left.max(before.min(after - gap));
    (end, after.max(right.min(end + gap)))
}

pub(crate) struct Handoff {
    pub conflict: bool,
    pub previous: usize,
    pub next: usize,
    pub times: [f64; 2],
}
pub(crate) fn resolve(lines: &[PlacedLine]) -> Vec<Handoff> {
    let mut order: Vec<usize> = (0..lines.len()).collect();
    order.sort_by(|&i, &j| {
        let a = &lines[i];
        let b = &lines[j];
        a.line
            .start
            .total_cmp(&b.line.start)
            .then(a.line.end.total_cmp(&b.line.end))
            .then(a.track.total_cmp(&b.track))
    });
    let mut windows: Vec<_> = lines.iter().map(|line| (line.start, line.end)).collect();
    let mut events = Vec::new();
    for (k, &i) in order.iter().enumerate() {
        let new = &lines[i];
        for &j in &order[..k] {
            let old = &lines[j];
            if !old.overlaps(new) {
                continue;
            }
            let (start, before) = windows[j];
            let (after, end) = windows[i];
            let gap = old.gap.max(new.gap);
            if before + gap <= after || end <= start {
                continue;
            }
            let (kind, lo, hi) = if old.line.required_end > new.line.required_start {
                (1., start.max(after), before.min(end))
            } else {
                let (tail, preview) = handoff(&old.line, before, &new.line, after, gap);
                if tail == before && preview == after {
                    continue;
                }
                windows[j].1 = tail;
                windows[i].0 = preview;
                (0., tail, preview)
            };
            events.push(Handoff {
                conflict: kind != 0.,
                previous: j,
                next: i,
                times: [lo, hi],
            });
        }
    }
    events
}

/// # Safety
/// Read count placed lines and store the byte count in out_len. The returned
/// allocation must be freed with kara_free_bytes. Each output event contains
/// five little-endian doubles (kind, previous, next, time1, time2).
#[no_mangle]
pub unsafe extern "C" fn kara_track_handoffs(
    ptr: *const PlacedLine,
    count: usize,
    out_len: *mut usize,
) -> *mut u8 {
    let lines = if count == 0 {
        &[]
    } else {
        slice::from_raw_parts(ptr, count)
    };
    let bytes = resolve(lines)
        .into_iter()
        .flat_map(|h| {
            [
                f64::from(h.conflict),
                h.previous as f64,
                h.next as f64,
                h.times[0],
                h.times[1],
            ]
        })
        .flat_map(f64::to_le_bytes)
        .collect::<Vec<_>>()
        .into_boxed_slice();
    *out_len = bytes.len();
    Box::into_raw(bytes) as *mut u8
}
