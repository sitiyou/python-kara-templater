//! Batch lyric orchestration shared by native and WebAssembly hosts.
//! The bridge uses contiguous arrays of doubles so that neither host has
//! to recreate the Rust allocator's object graph.
use std::collections::BTreeMap;
use std::slice;
mod affine;
mod ass;
mod atlas;
mod bindings;
mod cells;
mod clips;
mod coverage;
mod cues;
mod document;
mod draws;
mod event_text;
mod font;
mod front;
mod gradient;
mod highlights;
mod hook_index;
mod lyrics;
mod masks;
mod material;
mod motion_records;
mod motion_shader;
mod packed;
mod pages;
mod parameters;
mod particles;
mod path;
mod portable_scene;
mod records;
mod relocate;
mod ruby_layout;
mod scanline;
mod scene;
mod shader;
mod shader_overlay;
mod source_records;
mod text_bounds;
mod timeline;
mod track_window;
mod tracks;
mod transitions;
mod unit_timing;
mod vertical;

#[repr(C)]
#[derive(Clone, Copy)]
pub struct Line {
    start: f64,
    end: f64,
    required_start: f64,
    required_end: f64,
    preview: f64,
    tail: f64,
    entrance: f64,
    exit: f64,
    lead: f64,
    adaptive: f64,
}

impl Line {
    fn adaptive_boundary(&self, before: f64, new: &Self) -> f64 {
        let gap = new.start - self.end;
        let motion = self.exit + new.entrance;
        let desired = if gap < motion {
            self.end + gap * self.exit / motion
        } else {
            before.min(new.start - new.entrance)
        };
        self.required_end.max(new.required_start.min(desired))
    }
}

#[repr(C)]
#[derive(Clone, Copy, Default)]
pub struct Assignment {
    row: f64,
    start: f64,
    end: f64,
    previous: f64,
    following: f64,
}

fn schedule(
    lines: &[Line],
    output: &mut [Assignment],
    rows: usize,
    available: bool,
    reset_on_lead: bool,
    reset_after: f64,
) -> usize {
    let mut occupied = BTreeMap::<usize, usize>::new();
    let mut next_row = 0;
    let mut latest_end = f64::NEG_INFINITY;
    for (i, line) in lines.iter().enumerate() {
        if (reset_on_lead && line.lead != 0.) || line.start - latest_end >= reset_after {
            next_row = 0;
        }
        let mut row = next_row;
        if available {
            for offset in 0..rows {
                let candidate = (next_row + offset) % rows;
                if occupied
                    .get(&candidate)
                    .is_none_or(|&j| lines[j].required_end <= line.required_start)
                {
                    row = candidate;
                    break;
                }
            }
        }
        let mut current = Assignment {
            row: row as f64,
            start: line.preview,
            end: line.tail,
            previous: -1.,
            following: -1.,
        };
        if let Some(j) = occupied.insert(row, i) {
            let prior = &mut output[j];
            let old = &lines[j];
            if old.required_end > line.required_start {
                current.previous = j as f64;
                output[i] = current;
                return i + 1;
            }
            if prior.end > current.start {
                let boundary = if line.adaptive != 0. {
                    old.adaptive_boundary(prior.end, line)
                } else {
                    current.start.max(old.required_end)
                };
                if prior.end > boundary {
                    prior.end = boundary;
                    prior.following = i as f64;
                }
                if current.start < boundary {
                    current.start = boundary;
                    current.previous = j as f64;
                }
            }
        }
        output[i] = current;
        next_row = (row + 1) % rows;
        latest_end = latest_end.max(line.end);
    }
    0
}

/// # Safety
/// For nonempty batches, input and output must point to disjoint contiguous
/// arrays of the declared length, readable and writable respectively.
#[no_mangle]
pub unsafe extern "C" fn kara_schedule(
    input: *const Line,
    output: *mut Assignment,
    count: usize,
    rows: u32,
    available: u32,
    reset_on_lead: u32,
    reset_after: f64,
) -> usize {
    if count == 0 {
        return 0;
    }
    if rows == 0 {
        return usize::MAX;
    }
    schedule(
        slice::from_raw_parts(input, count),
        slice::from_raw_parts_mut(output, count),
        rows as usize,
        available != 0,
        reset_on_lead != 0,
        reset_after,
    )
}

#[repr(C)]
pub struct Occupant {
    slot: f64,
    start: f64,
    end: f64,
    extent: f64,
}

/// # Safety
/// Input and output must contain count occupants and doubles respectively,
/// with the same pointer requirements as kara_schedule. Slots start at zero
/// at the anchor edge and occupants of a slot have disjoint display times.
#[no_mangle]
pub unsafe extern "C" fn kara_lane_distances(
    input: *const Occupant,
    output: *mut f64,
    count: usize,
    body: f64,
    clearance: f64,
) {
    if count == 0 {
        return;
    }
    let lines = slice::from_raw_parts(input, count);
    let distances = slice::from_raw_parts_mut(output, count);
    lane_distances(lines, distances, body, clearance);
}

fn lane_distances(lines: &[Occupant], distances: &mut [f64], body: f64, clearance: f64) {
    let mut lanes = BTreeMap::<usize, Vec<usize>>::new();
    for (i, line) in lines.iter().enumerate() {
        lanes.entry(line.slot as usize).or_default().push(i);
    }
    for lane in lanes.values_mut() {
        lane.sort_by(|&i, &j| lines[i].start.total_cmp(&lines[j].start));
    }
    let step = body + clearance;
    for (&slot, current) in &lanes {
        for &i in current {
            let mut distance: Option<f64> = None;
            for (&prior, peers) in lanes.range(..slot) {
                let index = peers.partition_point(|&j| lines[j].end <= lines[i].start);
                for &j in &peers[index..] {
                    if lines[j].start >= lines[i].end {
                        break;
                    }
                    let d = distances[j]
                        + lines[j].extent
                        + clearance
                        + (slot - prior - 1) as f64 * step;
                    distance = Some(distance.map_or(d, |old| old.max(d)));
                }
            }
            distances[i] = distance.unwrap_or(slot as f64 * step);
        }
    }
}

// WebAssembly hosts allocate transient, aligned typed-array storage in
// module memory. Native callers lend their existing arrays directly.
#[cfg(target_arch = "wasm32")]
#[no_mangle]
pub extern "C" fn kara_alloc(length: usize) -> *mut f64 {
    Box::into_raw(vec![0.; length].into_boxed_slice()) as *mut f64
}

#[cfg(target_arch = "wasm32")]
#[no_mangle]
/// # Safety
/// ptr and length must identify the same live allocation from kara_alloc.
pub unsafe extern "C" fn kara_free(ptr: *mut f64, length: usize) {
    drop(Box::from_raw(std::ptr::slice_from_raw_parts_mut(
        ptr, length,
    )));
}
