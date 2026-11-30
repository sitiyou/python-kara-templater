//! Resolve ordered edits to the face, backing strokes and glow of an editable row.
use serde::Deserialize;
use std::{collections::HashMap, slice};

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
enum Edit {
    Scale(Vec<usize>),
    Release((f64, Vec<usize>)),
    Tint((usize, Vec<usize>)),
    ClearTints(Vec<usize>),
}

#[derive(Deserialize)]
struct Row {
    // Source mask (when keyed), absolute clock origin.
    inks: Vec<(Option<usize>, f64)>,
    edits: Vec<Edit>,
}

#[derive(Default, Clone)]
struct Paint {
    scaled: bool,
    releases: Vec<f64>,
    tints: Vec<usize>,
}

fn clock_bits(t: f64) -> u64 {
    if t == 0. {
        0
    } else {
        t.to_bits()
    }
}

type Change = (usize, bool, Option<usize>, Vec<usize>);
type Release = (usize, f64, Vec<f64>);

fn plan(row: Row) -> Result<(Vec<Change>, Vec<Release>), &'static str> {
    let mut paints = vec![Paint::default(); row.inks.len()];
    for edit in row.edits {
        let slots = match &edit {
            Edit::Scale(s) | Edit::ClearTints(s) | Edit::Tint((_, s)) | Edit::Release((_, s)) => s,
        };
        for &i in slots {
            let p = paints.get_mut(i).ok_or("invalid glyph paint slot")?;
            match edit {
                Edit::Scale(_) => {
                    // A later target starts its aliases from their source masks.
                    p.scaled = true;
                    p.releases.clear();
                }
                Edit::Release((at, _)) if row.inks[i].0.is_some() => p.releases.push(at),
                Edit::Release(_) => (),
                Edit::Tint((material, _)) => p.tints.push(material),
                Edit::ClearTints(_) => p.tints.clear(),
            }
        }
    }

    let mut tracks = Vec::new();
    let mut shared = HashMap::new();
    let mut changes = Vec::new();
    for (i, p) in paints.into_iter().enumerate() {
        if !p.scaled && p.releases.is_empty() && p.tints.is_empty() {
            continue;
        }
        let mask = if p.releases.is_empty() {
            None
        } else {
            let (source, origin) = row.inks[i];
            let source = source.ok_or("missing glyph source mask")?;
            let key = (
                source,
                clock_bits(origin),
                p.releases
                    .iter()
                    .copied()
                    .map(clock_bits)
                    .collect::<Vec<_>>(),
            );
            let index = shared.entry(key).or_insert(tracks.len());
            if *index == tracks.len() {
                tracks.push((source, origin, p.releases));
            }
            Some(*index)
        };
        changes.push((i, p.scaled, mask, p.tints));
    }
    Ok((changes, tracks))
}

/// # Safety
/// Request spans len UTF-8 bytes. Return ordered ink changes and the unique
/// (source mask, origin, release times) tracks. Free with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_glyph_paint_edits(
    ptr: *const u8,
    len: usize,
    size: &mut usize,
) -> *mut u8 {
    let result = serde_json::from_slice(slice::from_raw_parts(ptr, len))
        .map_err(|e| e.to_string())
        .and_then(|row| plan(row).map_err(str::to_owned));
    crate::ass::response(result, size)
}

/// Retime a glyph sharing the old row window, preserving its local clock.
/// Flags indicate explicit origin, presence of rectangle keys, and permission
/// to trim the keys. Measured source glyphs keep their complete original mask.
#[no_mangle]
pub extern "C" fn kara_retime_glyph(
    old_start: f64,
    old_end: f64,
    start: f64,
    end: f64,
    ink_start: f64,
    ink_end: f64,
    origin: f64,
    first: f64,
    last: f64,
    flags: u32,
) -> i32 {
    let windows = [(old_start, old_end), (start, end), (ink_start, ink_end)];
    if flags > 7
        || windows
            .iter()
            .any(|&(a, b)| !(a.is_finite() && b.is_finite() && 0. <= a && a < b))
        || flags & 2 != 0 && !(first.is_finite() && last.is_finite() && first <= last)
    {
        return -1;
    }
    if old_start != ink_start || old_end != ink_end {
        return 0;
    }
    let origin = if flags & 1 == 0 { ink_start } else { origin };
    let limit = end - origin;
    let trim = flags & 6 == 6 && last > limit;
    if start == old_start && end == old_end && flags & 1 != 0 && !trim {
        return 0;
    }
    if !(0. <= origin && origin <= end) {
        return 3;
    }
    if flags & 2 != 0 {
        let (first, last) = if trim {
            (first.min(limit), limit)
        } else {
            (first, last)
        };
        if crate::timeline::seconds(first) < -origin
            || crate::timeline::seconds(last) > crate::timeline::seconds(limit)
        {
            return 4;
        }
    }
    if trim {
        2
    } else {
        1
    }
}
