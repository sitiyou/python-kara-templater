//! Lower bounded coverage planes into per-tile draw commands in painter order.
//! A layout is independent of record addresses, so moving paint or changing
//! a clip clock can reuse it. Workers bind their local addresses afterwards.
pub(crate) mod bands;
mod paint;
use super::hook_index::{Reader, TileCommand};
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
        let n = planes[0].len().max(planes[1].len());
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




fn command_records_into(
    table: &mut super::records::Table,
    layout: &[u8],
    descriptors: &[u8],
    flags: u32,
    addresses: &mut Vec<u32>,
    out: &mut Vec<TileCommand>,
) -> Result<bool> {
    let mut input = Reader(descriptors);
    let count = 9 + usize::from(flags & 4 != 0);
    let mut state = [0; 10];
    let state = &mut state[..count];
    for v in state.iter_mut() {
        *v = input.u32()?;
    }
    let planes = input.0;
    if planes.len() % 12 != 0 {
        return Err("invalid plane records");
    }
    let local = flags & 1 != 0;
    let mut state_tags = [0; 10];
    let state_tags = &mut state_tags[..count];
    if local {
        for i in [0, 1, 3, 4, 5, 6] {
            state_tags[i] = u8::from(f32::from_bits(state[i]) >= 0.);
        }
        if count == 10 {
            state_tags[9] = u8::from(f32::from_bits(state[9]) >= 0.);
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
            let mut direct = [0; 13];
            let direct = &mut direct[..count + 3];
            direct[..3].copy_from_slice(&plane);
            direct[3..].copy_from_slice(state);
            let mut direct_kinds = [0; 13];
            let direct_kinds = &mut direct_kinds[..count + 3];
            direct_kinds[..3].copy_from_slice(&tags);
            direct_kinds[3..].copy_from_slice(state_tags);
            table.add(direct, direct_kinds, false)?
        } else {
            batches = true;
            let state_addr = table.add(state, state_tags, false)?;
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
    out.reserve(draws.0.len() / 12);
    while !draws.0.is_empty() {
        let tile = draws.u32()?;
        let &record = addresses
            .get(draws.u32()? as usize)
            .ok_or("invalid tile draw command")?;
        let planes = draws.u32()?;
        out.push(TileCommand { tile, record, planes });
    }
    Ok(batches)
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
        let face = table.add(&self.face.map(scalar), &[0, 0, 0, 0, crate::records::MASK_UV, 0], false)?;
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


mod spans;
pub(crate) use spans::{PlaneSet, Span, SpanBuilder};

