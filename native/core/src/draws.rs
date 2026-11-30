//! Lower bounded coverage planes into per-tile draw commands in painter order.
//! A layout is independent of record addresses, so moving paint or changing
//! a clip clock can reuse it. Workers bind their local addresses afterwards.
pub(crate) mod bands;
mod paint;
use super::hook_index::Reader;
use crate::records::FxBuildHasher;
use std::collections::HashMap;

const MAX_TILES: u32 = 2048 * 8192 * 4;
type Result<T> = std::result::Result<T, &'static str>;

fn word(out: &mut Vec<u8>, n: usize) {
    out.extend((n as u32).to_le_bytes());
}

fn batches(input: &[u8]) -> Result<Vec<u8>> {
    let mut data = Reader(input);
    let cols = data.u32()?;
    let rows = data.u32()?;
    let count = cols
        .checked_mul(rows)
        .filter(|&n| n <= MAX_TILES)
        .ok_or("tile grid exceeds texture capacity")?;
    let mut tiles = Vec::<(u32, [Vec<u32>; 2])>::new();
    let mut locations = HashMap::<u32, usize, FxBuildHasher>::default();
    let mut index = 0;
    while !data.0.is_empty() {
        let variant = data.u32()? as usize;
        let (x0, y0, x1, y1) = (data.u32()?, data.u32()?, data.u32()?, data.u32()?);
        if variant > 1 || x0 > cols || y0 > rows || x1 > cols || y1 > rows {
            return Err("invalid coverage rectangle");
        }
        for y in y0..y1 {
            for x in x0..x1 {
                let tile = y * cols + x;
                let slot = *locations.entry(tile).or_insert_with(|| {
                    let i = tiles.len();
                    tiles.push((tile, Default::default()));
                    i
                });
                tiles[slot].1[variant].push(index);
            }
        }
        index += 1;
    }
    debug_assert!(tiles.len() <= count as usize);
    let mut unique = HashMap::<[Vec<u32>; 2], usize, FxBuildHasher>::default();
    let mut commands = Vec::new();
    let mut body = Vec::new();
    for (tile, planes) in tiles {
        let n = planes[0].len() + planes[1].len();
        let next = unique.len();
        let reference = *unique.entry(planes).or_insert_with_key(|key| {
            word(&mut commands, key[0].len());
            word(&mut commands, key[1].len());
            for &p in key.iter().flatten() {
                commands.extend(p.to_le_bytes());
            }
            next
        });
        body.extend(tile.to_le_bytes());
        word(&mut body, reference);
        word(&mut body, n);
    }
    let mut output = Vec::with_capacity(4 + commands.len() + body.len());
    word(&mut output, unique.len());
    output.extend(commands);
    output.extend(body);
    Ok(output)
}

fn link(input: &[u8]) -> Result<Vec<u8>> {
    let mut stream = Reader(input);
    let mut out = Vec::with_capacity(input.len());
    while !stream.0.is_empty() {
        let n = stream.u32()? as usize;
        let addresses = stream.take(n.checked_mul(4).ok_or("invalid draw count")?)?;
        out.extend(stream.take(20)?); // f64 start/end and absolute i32 painter order
        let tiles = stream.u32()?;
        out.extend(tiles.to_le_bytes());
        for _ in 0..tiles {
            out.extend(stream.take(4)?);
            let i = stream.u32()? as usize;
            if i >= n {
                return Err("invalid draw command");
            }
            out.extend(&addresses[4 * i..4 * i + 4]);
            out.extend(stream.take(4)?);
        }
    }
    Ok(out)
}

/// # Safety
/// ptr spans len bytes and size is writable. Return a buffer owned by the
/// caller, released with kara_free_bytes. A null pointer signals invalid input.
#[no_mangle]
pub unsafe extern "C" fn kara_draw_batches(
    ptr: *const u8,
    len: usize,
    size: *mut usize,
    bind: u32,
) -> *mut u8 {
    let input = std::slice::from_raw_parts(ptr, len);
    let result = if bind == 0 {
        batches(input)
    } else {
        link(input)
    };
    match result {
        Ok(data) => {
            *size = data.len();
            Box::into_raw(data.into_boxed_slice()) as *mut u8
        }
        Err(_) => {
            *size = 0;
            std::ptr::null_mut()
        }
    }
}

fn command_records(
    table: &mut super::records::Table,
    layout: &[u8],
    descriptors: &[u8],
    flags: u32,
) -> Result<Vec<u8>> {
    let mut addresses = Vec::new();
    let mut out = Vec::new();
    command_records_into(table, layout, descriptors, flags, &mut addresses, &mut out)?;
    Ok(out)
}

fn command_records_into(
    table: &mut super::records::Table,
    layout: &[u8],
    descriptors: &[u8],
    flags: u32,
    addresses: &mut Vec<u32>,
    out: &mut Vec<u8>,
) -> Result<()> {
    let mut input = Reader(descriptors);
    let mut state = [0; 9];
    for v in &mut state {
        *v = input.u32()?;
    }
    let planes = input.0;
    if planes.len() % 12 != 0 {
        return Err("invalid plane records");
    }
    let local = flags & 1 != 0;
    let mut state_tags = [0; 9];
    if local {
        for i in [0, 1, 3, 4, 5, 6] {
            state_tags[i] = u8::from(f32::from_bits(state[i]) >= 0.);
        }
    }
    let paint = |index: u32| -> Result<([u32; 3], [u8; 3])> {
        let first = (index as usize)
            .checked_mul(12)
            .ok_or("invalid plane index")?;
        let mut fields = Reader(planes.get(first..).ok_or("invalid plane index")?);
        let words = [fields.u32()?, fields.u32()?, fields.u32()?];
        let tags = words.map(|v| u8::from(local && f32::from_bits(v) >= 0.));
        Ok((words, tags))
    };
    let mut draws = Reader(layout);
    let n = draws.u32()?;
    addresses.clear();
    let mut batches = false;
    let mut words = Vec::new();
    let mut kinds = Vec::new();
    for _ in 0..n {
        let primary = draws.u32()?;
        let alternate = draws.u32()?;
        let address = if flags & 2 == 0 && primary == 1 && alternate == 0 {
            let (plane, tags) = paint(draws.u32()?)?;
            let mut direct = [0; 12];
            direct[..3].copy_from_slice(&plane);
            direct[3..].copy_from_slice(&state);
            let mut direct_kinds = [0; 12];
            direct_kinds[..3].copy_from_slice(&tags);
            direct_kinds[3..].copy_from_slice(&state_tags);
            table.add(&direct, &direct_kinds, false)?
        } else {
            batches = true;
            let state_addr = table.add(&state, &state_tags, false)?;
            words.clear();
            words.extend_from_slice(&[
                (-4. - state_addr as f32).to_bits(),
                (primary as f32).to_bits(),
                (alternate as f32).to_bits(),
            ]);
            kinds.clear();
            kinds.extend_from_slice(&[if local { 2 } else { 0 }, 0, 0]);
            for _ in 0..primary
                .checked_add(alternate)
                .ok_or("invalid plane count")?
            {
                let (plane, tags) = paint(draws.u32()?)?;
                words.push((table.add(&plane, &tags, false)? as f32).to_bits());
                kinds.push(local as u8);
            }
            table.add(&words, &kinds, false)?
        };
        addresses.push(address);
    }
    out.clear();
    out.reserve(draws.0.len() + 1);
    out.push(u8::from(batches));
    while !draws.0.is_empty() {
        out.extend(draws.take(4)?);
        let address = addresses
            .get(draws.u32()? as usize)
            .ok_or("invalid tile draw command")?;
        out.extend(address.to_le_bytes());
        out.extend(draws.take(4)?);
    }
    Ok(())
}

/// # Safety
/// table is uniquely borrowed and input arrays span their declared lengths.
/// The first returned byte is the batch flag or 255 for an error message.
/// Release the result with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_command_records(
    table: *mut super::records::Table,
    layout: *const u8,
    layout_len: usize,
    words: *const u8,
    words_len: usize,
    flags: u32,
    out: *mut usize,
) -> *mut u8 {
    let result = command_records(
        &mut *table,
        std::slice::from_raw_parts(layout, layout_len),
        std::slice::from_raw_parts(words, words_len),
        flags,
    );
    let data = result.unwrap_or_else(|e| {
        let mut v = vec![255];
        v.extend(e.as_bytes());
        v
    });
    *out = data.len();
    Box::into_raw(data.into_boxed_slice()) as *mut u8
}

#[derive(Clone)]
pub(super) struct FixedStroke {
    pub grid: std::sync::Arc<[u32]>,
    pub face: [f64; 6],
    pub mode: u32,
    pub radius: f64,
    pub sigma: f64,
    pub shadow: [f64; 2],
}

impl FixedStroke {
    fn record(&self, table: &mut super::records::Table, local: u8) -> Result<u32> {
        let scalar = |v: f64| (v as f32).to_bits();
        let face = table.add(&self.face.map(scalar), &[0, 0, 0, 0, local * 3, 0], false)?;
        let grid = table.add(&self.grid, &[], false)?;
        table.add(
            &[
                grid as f64,
                face as f64,
                self.radius,
                self.sigma,
                f64::from(self.mode),
                self.shadow[0],
                self.shadow[1],
            ]
            .map(scalar),
            &[local, local, 0, 0, 0, 0, 0],
            false,
        )
    }
}

/// # Safety
/// Table is uniquely borrowed, grid holds n aligned float words, params holds eleven doubles.
#[no_mangle]
pub unsafe extern "C" fn kara_fixed_register(
    table: *mut super::records::Table,
    grid: *const u32,
    n: usize,
    params: *const [f64; 11],
) -> i32 {
    let table = &mut *table;
    let &[x, y, w, h, u, v, radius, sigma, mode, dx, dy] = &*params;
    let Ok(id) = i32::try_from(table.strokes.len()) else {
        return -1;
    };
    if !(4..=super::records::CAPACITY).contains(&n) || !(0. ..=2.).contains(&mode) {
        return -1;
    }
    table.strokes.push(FixedStroke {
        grid: std::slice::from_raw_parts(grid, n).into(),
        face: [x, y, w, h, u, v],
        radius,
        sigma,
        mode: mode as u32,
        shadow: [dx, dy],
    });
    id
}

/// # Safety
/// Table is uniquely borrowed and id refers to a stroke registered in that table.
#[no_mangle]
pub unsafe extern "C" fn kara_fixed_record(
    table: *mut super::records::Table,
    id: usize,
    local: u32,
) -> i32 {
    let table = &mut *table;
    table
        .strokes
        .get(id)
        .cloned()
        .and_then(|s| s.record(table, u8::from(local != 0)).ok())
        .map_or(-1, |v| v as i32)
}
mod spans;
pub(crate) use spans::{PlaneSet, Span, SpanBuilder};

/// # Safety
/// table is uniquely borrowed and ptr spans len bytes. The response starts
/// with its batching flag, or 255 followed by a diagnostic. Free using out.
#[no_mangle]
pub unsafe extern "C" fn kara_resolved_draws(
    table: *mut super::records::Table,
    ptr: *const u8,
    len: usize,
    flags: u32,
    out: *mut usize,
) -> *mut u8 {
    let table = &mut *table;
    let strokes = std::mem::take(&mut table.strokes);
    let result = spans::resolved(table, std::slice::from_raw_parts(ptr, len), flags, &strokes);
    table.strokes = strokes;
    let bytes = result.unwrap_or_else(|e| {
        let mut response = vec![255];
        response.extend(e.as_bytes());
        response
    });
    *out = bytes.len();
    Box::into_raw(bytes.into_boxed_slice()) as *mut u8
}
