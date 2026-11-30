//! Validate local animation clocks and intern timelines used by multiple visual objects.
use super::{conflict, Clip};
use crate::hook_index::Reader;
use std::{collections::HashMap, slice};

const REFERENCE: u32 = 1 << 16;
const BEFORE_ZERO: u32 = 2 << 16;
const AFTER_END: u32 = 3 << 16;

struct Timeline {
    channels: u32,
    conflict: u32,
}
impl Timeline {
    fn new(clips: &[Clip]) -> Self {
        Self {
            channels: clips.iter().fold(0, |bits, clip| bits | clip.channels),
            conflict: conflict(clips),
        }
    }

    fn check(&self, clips: &[Clip], origin: f64, end: f64, reference: u32) -> u32 {
        if self.channels & reference != 0 {
            return REFERENCE;
        }
        if self.conflict != 0 {
            return self.conflict;
        }
        // Conflicts use canonical clock boundaries. Lifetime diagnostics follow
        // declaration order and check the unrounded local clip endpoints.
        for clip in clips {
            if clip.start < -origin - 1e-9 {
                return BEFORE_ZERO;
            }
            if clip.start + clip.duration > end - origin + 1e-9 {
                return AFTER_END;
            }
        }
        0
    }
}

/// # Safety
/// ptr spans count initialized Clip values; the node's lifetime and origin are valid.
#[no_mangle]
pub unsafe extern "C" fn kara_check_visual_clips(
    ptr: *const Clip,
    count: usize,
    origin: f64,
    end: f64,
    reference: u32,
) -> u32 {
    if count == 0 {
        return 0;
    }
    let clips = slice::from_raw_parts(ptr, count);
    Timeline::new(clips).check(clips, origin, end, reference)
}

fn bind(catalog: &[Clip], bytes: &[u8]) -> Option<Vec<u8>> {
    let mut input = Reader(bytes);
    let mut slots = HashMap::new();
    let mut timelines = Vec::new();
    let mut checked = HashMap::new();
    let mut nodes = Vec::new();
    let mut definitions = Vec::new();
    while !input.0.is_empty() {
        let origin = input.time().ok()?;
        let end = input.time().ok()?;
        if origin < 0. || end < origin {
            return None;
        }
        let reference = input.u32().ok()?;
        let count = input.u32().ok()?;
        let ids = input.take((count as usize).checked_mul(4)?).ok()?;
        let slot = if let Some(&slot) = slots.get(ids) {
            slot
        } else {
            let clips = ids
                .chunks_exact(4)
                .map(|v| {
                    catalog
                        .get(u32::from_le_bytes(v.try_into().unwrap()) as usize)
                        .copied()
                })
                .collect::<Option<Vec<_>>>()?;
            let slot = timelines.len();
            timelines.push((Timeline::new(&clips), clips));
            slots.insert(ids, slot);
            definitions.extend(count.to_le_bytes());
            definitions.extend(ids);
            slot
        };
        let (timeline, clips) = &timelines[slot];
        let status = *checked
            .entry((slot, origin.to_bits(), end.to_bits(), reference))
            .or_insert_with(|| timeline.check(clips, origin, end, reference));
        nodes.extend(u32::try_from(slot).ok()?.to_le_bytes());
        nodes.extend(status.to_le_bytes());
    }
    let mut out = Vec::with_capacity(4 + definitions.len() + nodes.len());
    out.extend(u32::try_from(timelines.len()).ok()?.to_le_bytes());
    out.extend(definitions);
    out.extend(nodes);
    Some(out)
}

/// # Safety
/// catalog spans count Clip records, ptr spans len bytes of clocks and clip IDs.
/// Free the returned timeline definitions and node assignments with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_bind_visual_timelines(
    catalog: *const Clip,
    count: usize,
    ptr: *const u8,
    len: usize,
    out: *mut usize,
) -> *mut u8 {
    let catalog = if count == 0 {
        &[]
    } else {
        slice::from_raw_parts(catalog, count)
    };
    let Some(bytes) = bind(catalog, slice::from_raw_parts(ptr, len)) else {
        *out = 0;
        return std::ptr::null_mut();
    };
    *out = bytes.len();
    Box::into_raw(bytes.into_boxed_slice()) as *mut u8
}
