//! Edit rectangle masks in their original local clock, preserving hard resets.
use super::{bounds_at, validate_rectangles};
use std::{cmp::Ordering, slice};

type Record = [f64; 5];
fn key(t: f64, [l, top, r, b]: [f64; 4]) -> Record {
    [t, l, top, r, b]
}

pub(crate) fn release(source: &[Record], t: f64) -> Vec<Record> {
    let mut keys = source[..source.partition_point(|a| a[0] < t)].to_vec();
    keys.push(key(t, bounds_at(source, t, true)));
    keys.push(key(t, [-65536., -65536., 65536., 65536.]));
    keys
}

pub(crate) fn trim_end(source: &[Record], t: f64) -> Vec<Record> {
    if source.last().is_none_or(|k| k[0] <= t) {
        return source.to_vec();
    }
    let end = source.partition_point(|a| a[0] <= t);
    let mut keys = source[..end].to_vec();
    if end < source.len() && keys.last().is_none_or(|v| v[0] < t) {
        keys.push(key(t, bounds_at(source, t, false)));
    }
    keys
}

pub(crate) fn limit_rows(source: &[Record], top: f64, bottom: f64) -> Vec<Record> {
    source
        .iter()
        .map(|&[t, l, _, r, _]| [t, l, top, r, bottom])
        .collect()
}

pub(crate) fn outside_paths(
    source: &[Record],
    left: bool,
    offset: f64,
    paths: &[Vec<[f64; 3]>],
) -> Vec<Record> {
    let mut keys = source.to_vec();
    for path in paths {
        if path.is_empty() {
            continue;
        }
        let first = path[0][0];
        let last = path.last().unwrap()[0];
        keys.retain(|key| !(first <= key[0] && key[0] <= last));
        keys.push(key(first, bounds_at(source, first, true)));
        for p in path {
            let mut rect = bounds_at(source, p[0], false);
            rect[if left { 2 } else { 0 }] = p[1] + offset * p[2];
            keys.push(key(p[0], rect));
        }
        keys.push(key(last, bounds_at(source, last, false)));
    }
    keys.sort_by(|a, b| a[0].partial_cmp(&b[0]).unwrap_or(Ordering::Equal));
    keys
}

fn outside(source: &[Record], left: bool, offset: f64, mut paths: &[f64]) -> Option<Vec<Record>> {
    let mut keys = source.to_vec();
    while let Some((&len, rest)) = paths.split_first() {
        if len < 1. || len.fract() != 0. || len > (rest.len() / 3) as f64 {
            return None;
        }
        let (path, tail) = rest.split_at(3 * len as usize);
        paths = tail;
        let first = path[0];
        let last = path[path.len() - 3];
        keys.retain(|key| !(first <= key[0] && key[0] <= last));
        keys.push(key(first, bounds_at(source, first, true)));
        for p in path.chunks_exact(3) {
            let mut rect = bounds_at(source, p[0], false);
            rect[if left { 2 } else { 0 }] = p[1] + offset * p[2];
            keys.push(key(p[0], rect));
        }
        keys.push(key(last, bounds_at(source, last, false)));
    }
    keys.sort_by(|a, b| a[0].partial_cmp(&b[0]).unwrap_or(Ordering::Equal));
    Some(keys)
}

fn edit(source: &[Record], op: u32, args: &[f64]) -> Option<Vec<Record>> {
    if validate_rectangles(source) != 0 || args.iter().any(|v| !v.is_finite()) {
        return None;
    }
    let keys = match (op, args) {
        (0, &[top, bottom]) => source
            .iter()
            .map(|&[t, l, _, r, _]| [t, l, top, r, bottom])
            .collect(),
        (1, &[t]) => release(source, t),
        (2, &[t]) => {
            let end = source.partition_point(|a| a[0] <= t);
            let mut keys = source[..end].to_vec();
            if end < source.len() && keys.last().is_none_or(|v| v[0] < t) {
                keys.push(key(t, bounds_at(source, t, false)));
            }
            keys
        }
        (3 | 4, &[offset, ref paths @ ..]) => outside(source, op == 3, offset, paths)?,
        _ => return None,
    };
    (validate_rectangles(&keys) == 0).then_some(keys)
}

/// # Safety
/// The input spans `size` little-endian doubles, beginning with `count` five-double
/// rectangle keys followed by the edit arguments. Release with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_edit_rectangles(
    ptr: *const u8,
    size: usize,
    count: usize,
    op: u32,
    out: *mut usize,
) -> *mut u8 {
    if count == 0 || count > size / 5 {
        *out = 0;
        return std::ptr::null_mut();
    }
    let (keys, args) = slice::from_raw_parts(ptr, size * 8).split_at(count * 40);
    let source = crate::packed::records(keys);
    let args = crate::packed::records::<1>(args);
    let Some(keys) = edit(&source, op, args.as_flattened()) else {
        *out = 0;
        return std::ptr::null_mut();
    };
    let data: Vec<_> = keys
        .into_iter()
        .flatten()
        .flat_map(f64::to_le_bytes)
        .collect();
    *out = data.len();
    Box::into_raw(data.into_boxed_slice()) as *mut u8
}

fn append_track(out: &mut Vec<u8>, keys: &[Record]) {
    out.extend((keys.len() as f64).to_le_bytes());
    out.extend(keys.iter().flatten().flat_map(|v| v.to_le_bytes()));
}

fn cut_band(
    input: &[u8],
    left_count: usize,
    right_count: usize,
    width: f64,
    capped: bool,
) -> Option<Vec<u8>> {
    let (left, rest) = input.split_at_checked(left_count.checked_mul(40)?)?;
    let (right, rest) = rest.split_at_checked(right_count.checked_mul(40)?)?;
    if !width.is_finite() || width <= 0. || rest.len() % 8 != 0 {
        return None;
    }
    let args = crate::packed::records::<1>(rest);
    let (rows, paths) = args
        .as_flattened()
        .split_at_checked(if capped { 2 } else { 0 })?;
    if paths.is_empty() || args.as_flattened().iter().any(|v| !v.is_finite()) {
        return None;
    }
    let mut out = Vec::new();
    for (source, is_left) in [(left, true), (right, false)] {
        let source = crate::packed::records(source);
        if validate_rectangles(&source) != 0 {
            return None;
        }
        let offset = if is_left { -width / 2. } else { width / 2. };
        let margin = outside(&source, is_left, offset, paths)?;
        if validate_rectangles(&margin) != 0 {
            return None;
        }
        if let &[top, bottom] = rows {
            append_track(&mut out, &edit(&margin, 0, rows)?);
            append_track(&mut out, &edit(&source, 0, &[-65536., top])?);
            append_track(&mut out, &edit(&source, 0, &[bottom, 65536.])?);
        } else {
            append_track(&mut out, &margin);
        }
    }
    Some(out)
}

/// # Safety
/// ptr spans len bytes containing the left and right rectangle tracks, optional
/// top/bottom limits, then length-prefixed paths of (time, position, inverse scale).
/// All are little-endian doubles. Free the length-prefixed tracks with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_cut_scanline_masks(
    ptr: *const u8,
    len: usize,
    left_count: usize,
    right_count: usize,
    width: f64,
    capped: u32,
    out: &mut usize,
) -> *mut u8 {
    let Some(data) = cut_band(
        slice::from_raw_parts(ptr, len),
        left_count,
        right_count,
        width,
        capped != 0,
    ) else {
        *out = 0;
        return std::ptr::null_mut();
    };
    *out = data.len();
    Box::into_raw(data.into_boxed_slice()).cast()
}

/// Release the waiting ink of an allocated lyric row. Each track begins with
/// key count, release count and clock origin, then absolute release times and
/// five-double keys. Return length-prefixed key arrays in the same order.
fn release_row(mut data: &[f64]) -> Option<Vec<u8>> {
    fn count(n: f64, max: usize) -> Option<usize> {
        (n >= 1. && n <= max as f64 && n.fract() == 0.).then_some(n as usize)
    }
    let mut out = Vec::new();
    while let [n, m, origin, rest @ ..] = data {
        let (times, rest) = rest.split_at_checked(count(*m, rest.len())?)?;
        let (points, tail) = rest.split_at_checked(5 * count(*n, rest.len() / 5)?)?;
        let source: Vec<Record> = points
            .chunks_exact(5)
            .map(|p| p.try_into().unwrap())
            .collect();
        if !origin.is_finite() || validate_rectangles(&source) != 0 {
            return None;
        }
        let mut keys = source;
        for time in times {
            let local = crate::timeline::seconds(time - origin);
            if !local.is_finite() {
                return None;
            }
            keys = release(&keys, local);
        }
        if validate_rectangles(&keys) != 0 {
            return None;
        }
        append_track(&mut out, &keys);
        data = tail;
    }
    data.is_empty().then_some(out)
}

/// # Safety
/// ptr spans len little-endian doubles. Free the length-prefixed result with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_release_rectangles(
    ptr: *const u8,
    len: usize,
    out: *mut usize,
) -> *mut u8 {
    if len == 0 {
        *out = 0;
        return std::ptr::null_mut();
    }
    let data = crate::packed::records::<1>(slice::from_raw_parts(ptr, len * 8));
    let Some(result) = release_row(data.as_flattened()) else {
        *out = 0;
        return std::ptr::null_mut();
    };
    *out = result.len();
    Box::into_raw(result.into_boxed_slice()) as *mut u8
}
