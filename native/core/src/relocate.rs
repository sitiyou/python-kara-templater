//! Patch references in a worker's float texture before concatenating groups.
use std::slice;

fn relocate(
    values: &mut [f32],
    sites: &[u32],
    mapping: &[u32],
    base: u32,
    kind: u32,
) -> Option<()> {
    for &site in sites {
        let i = site as usize;
        let value = *values.get(i)?;
        match kind {
            0 => values[i] = value + base as f32,
            1 => values[i] = value - base as f32,
            2 | 3 => {
                if value < 0. || value.fract() != 0. {
                    return None;
                }
                let key = value as usize;
                if kind == 2 {
                    let key = key.checked_mul(2)?;
                    let coords = mapping.get(key..key.checked_add(2)?)?;
                    let dest = values.get_mut(i..i.checked_add(2)?)?;
                    dest[0] = coords[0] as f32;
                    dest[1] = coords[1] as f32;
                } else {
                    values[i] = *mapping.get(key)? as f32;
                }
            }
            _ => return None,
        }
    }
    Some(())
}

/// # Safety
/// Non-empty buffers have the declared lengths and do not overlap. Values
/// is a private working buffer and must be discarded on failure.
#[no_mangle]
pub unsafe extern "C" fn kara_relocate(
    values: *mut f32,
    len: usize,
    sites: *const u32,
    count: usize,
    mapping: *const u32,
    entries: usize,
    base: u32,
    kind: u32,
) -> i32 {
    if kind > 3 || base >= (1 << 24) {
        return -1;
    }
    if count == 0 {
        return 0;
    }
    if len == 0 {
        return -1;
    }
    let mapping = if entries == 0 {
        &[]
    } else {
        slice::from_raw_parts(mapping, entries)
    };
    let result = relocate(
        slice::from_raw_parts_mut(values, len),
        slice::from_raw_parts(sites, count),
        mapping,
        base,
        kind,
    );
    if result.is_some() {
        0
    } else {
        -1
    }
}
