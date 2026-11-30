//! Compile tile-local timelines into the shader's shared float texture.
use std::collections::HashMap;
use std::slice;

use super::records::{FxBuildHasher, Pool, CAPACITY};
type Result<T> = std::result::Result<T, &'static str>;

pub(super) struct Reader<'a>(pub(super) &'a [u8]);

impl<'a> Reader<'a> {
    pub(super) fn take(&mut self, size: usize) -> Result<&'a [u8]> {
        let (head, tail) = self.0.split_at_checked(size).ok_or("truncated tile span")?;
        self.0 = tail;
        Ok(head)
    }

    fn number<const N: usize>(&mut self) -> Result<[u8; N]> {
        Ok(self.take(N)?.try_into().unwrap())
    }
    pub(super) fn u32(&mut self) -> Result<u32> {
        Ok(u32::from_le_bytes(self.number()?))
    }
    fn i32(&mut self) -> Result<i32> {
        Ok(i32::from_le_bytes(self.number()?))
    }
    pub(super) fn time(&mut self) -> Result<f64> {
        let time = f64::from_le_bytes(self.number()?);
        if time.is_finite() {
            Ok(time)
        } else {
            Err("invalid tile interval")
        }
    }
}

struct Records {
    base: usize,
    values: Vec<u32>,
    offsets: Pool,
}

impl Records {
    fn add(&mut self, values: &[u32]) -> Result<u32> {
        self.offsets.address(self.base, &mut self.values, values)
    }
}

#[derive(Clone, Copy)]
struct Event {
    time: f64,
    order: i32,
    record: i32,
    planes: i32,
}

#[derive(Default)]
struct Work {
    delta: i128,
    excess: Option<(i32, i32, i64)>,
}

fn index(data: &[u8]) -> Result<Vec<u8>> {
    let mut input = Reader(data);
    let width = input.u32()? as usize;
    let height = input.u32()? as usize;
    let size = input.u32()? as usize;
    let base = input.u32()? as usize;
    let limit = input.u32()? as i64;
    let budget = i64::from_le_bytes(input.number()?);
    let start = input.time()?;
    let stop = input.time()?;
    index_groups(
        input,
        IndexSpec {
            width,
            height,
            size,
            base,
            limit,
            budget,
            start,
            stop,
        },
    )
}

struct IndexSpec {
    width: usize,
    height: usize,
    size: usize,
    base: usize,
    limit: i64,
    budget: i64,
    start: f64,
    stop: f64,
}
fn index_groups(mut input: Reader, spec: IndexSpec) -> Result<Vec<u8>> {
    let IndexSpec {
        width,
        height,
        size,
        base,
        limit,
        budget,
        start,
        stop,
    } = spec;
    if width == 0 || height == 0 || size == 0 || base >= CAPACITY {
        return Err("invalid scene dimensions or data offset");
    }
    let cols = width.div_ceil(size);
    let rows = height.div_ceil(size);
    let tile_count = cols
        .checked_mul(rows)
        .filter(|&n| n <= CAPACITY - base)
        .ok_or("hook data texture is full; export a shorter interval")?;
    // The final directory is allocated for every tile. During ingestion it maps
    // occupied tiles into dense event buffers without a tree lookup per span.
    let empty = (-1f32).to_bits();
    let mut directory = vec![empty; tile_count];
    let mut tiles = Vec::<(usize, Vec<Event>)>::new();
    while !input.0.is_empty() {
        let relocation = input.i32()?;
        let length = input.u32()? as usize;
        let mut spans = Reader(input.take(length)?);
        while !spans.0.is_empty() {
            let lo = spans.time()? + 0.;
            let hi = spans.time()? + 0.;
            if lo < 0. || lo >= hi {
                return Err("invalid tile interval");
            }
            let order = spans.i32()?;
            let draws = spans.u32()?;
            for _ in 0..draws {
                let tile = spans.u32()? as usize;
                if tile >= tile_count {
                    return Err("tile outside grid");
                }
                let record = spans
                    .i32()?
                    .checked_add(relocation)
                    .ok_or("invalid draw record")?;
                let planes = spans.i32()?;
                if planes < 0 || record < 0 {
                    return Err("invalid draw record");
                }
                if directory[tile] == empty {
                    directory[tile] = tiles.len() as u32;
                    tiles.push((tile, Vec::new()));
                }
                let events = &mut tiles[directory[tile] as usize].1;
                events.push(Event {
                    time: lo,
                    order,
                    record,
                    planes,
                });
                if hi < stop {
                    events.push(Event {
                        time: hi,
                        order,
                        record: -1,
                        planes: 0,
                    });
                }
            }
        }
    }
    tiles.sort_unstable_by_key(|(tile, _)| *tile);
    let mut work = HashMap::<u64, Work, FxBuildHasher>::default();
    let mut records = Records {
        base,
        values: Vec::new(),
        offsets: Pool::default(),
    };
    let mut active = Vec::<Event>::new();
    let mut track = Vec::new();
    let mut commands = Vec::new();
    for (tile, mut events) in tiles {
        directory[tile] = empty;
        events.sort_unstable_by(|a, b| {
            a.time
                .to_bits()
                .cmp(&b.time.to_bits())
                .then(a.order.cmp(&b.order))
                .then(a.record.cmp(&b.record))
        });
        let area = size.min(width - tile % cols * size) as i128
            * size.min(height - tile / cols * size) as i128;
        active.clear();
        track.clear();
        track.extend_from_slice(&[0, (start as f32).to_bits(), empty]);
        let mut count = 0i64;
        for group in events.chunk_by(|a, b| a.time == b.time) {
            let time = group[0].time;
            let prev = count;
            let mut idx = 0;
            while idx < group.len() {
                let mut event = group[idx];
                idx += 1;
                while idx < group.len() && group[idx].order == event.order {
                    event = group[idx];
                    idx += 1;
                }
                match active.binary_search_by_key(&event.order, |e| e.order) {
                    Ok(i) => {
                        count -= i64::from(active[i].planes);
                        if event.record < 0 {
                            active.remove(i);
                        } else {
                            active[i] = event;
                        }
                    }
                    Err(i) if event.record >= 0 => active.insert(i, event),
                    _ => {}
                }
                count += i64::from(event.planes);
            }
            // Song times are nonnegative; unsigned IEEE bits have time order.
            if time < 0. {
                return Err("invalid tile interval");
            }
            let step = work
                .entry(if time == 0. { 0 } else { time.to_bits() })
                .or_default();
            step.delta += i128::from(count - prev) * area;
            if count > limit && step.excess.is_none() {
                let owner = active.iter().rev().max_by_key(|e| e.planes).unwrap().order;
                step.excess = Some((tile as i32, owner, count));
            }
            let addr = if active.is_empty() {
                empty
            } else {
                commands.clear();
                commands.push((active.len() as f32).to_bits());
                commands.extend(active.iter().map(|e| (e.record as f32).to_bits()));
                (records.add(&commands)? as f32).to_bits()
            };
            if time == start {
                *track.last_mut().unwrap() = addr;
            } else if track.last() != Some(&addr) {
                track.extend([(time as f32).to_bits(), addr]);
            }
        }
        if track.len() > 3 || track[2] != empty {
            track[0] = (((track.len() - 1) / 2) as f32).to_bits();
            directory[tile] = (records.add(&track)? as f32).to_bits();
        }
    }
    let mut total = 0i128;
    let mut times: Vec<_> = work.into_iter().collect();
    times.sort_unstable_by_key(|(time, _)| *time);
    for (time, step) in times {
        total += step.delta;
        if step.excess.is_some() || total > i128::from(budget) {
            let (tile, owner, count) =
                step.excess
                    .unwrap_or((-1, -1, i64::try_from(total).unwrap_or(i64::MAX)));
            let mut out = (-1i32).to_le_bytes().to_vec();
            out.extend(time.to_le_bytes());
            out.extend(tile.to_le_bytes());
            out.extend(owner.to_le_bytes());
            out.extend(count.to_le_bytes());
            out.extend(if tile < 0 { budget } else { limit }.to_le_bytes());
            return Ok(out);
        }
    }
    let root = records.add(&directory)?;
    let mut out = Vec::with_capacity((1 + records.values.len()) * 4);
    out.extend((root as i32).to_le_bytes());
    for value in records.values {
        out.extend(value.to_le_bytes());
    }
    Ok(out)
}

fn deliver(result: Result<Vec<u8>>, out_len: &mut usize) -> *mut u8 {
    let result = result
        .unwrap_or_else(|error| {
            let mut out = (-2i32).to_le_bytes().to_vec();
            out.extend(error.as_bytes());
            out
        })
        .into_boxed_slice();
    *out_len = result.len();
    Box::into_raw(result) as *mut u8
}

/// # Safety
/// Input spans length readable bytes. out_len points to a writable usize.
/// Release the returned allocation with kara_free_bytes using that length.
#[no_mangle]
pub unsafe extern "C" fn kara_hook_index(
    input: *const u8,
    length: usize,
    out_len: *mut usize,
) -> *mut u8 {
    deliver(index(slice::from_raw_parts(input, length)), &mut *out_len)
}

/// # Safety
/// Input contains length-prefixed span groups (signed relocation, byte count,
/// spans). Other pointer and result ownership requirements match kara_hook_index.
#[no_mangle]
pub unsafe extern "C" fn kara_scene_index(
    input: *const u8,
    length: usize,
    out: *mut usize,
    width: u32,
    height: u32,
    offset: u32,
    start: f64,
    end: f64,
) -> *mut u8 {
    let groups = slice::from_raw_parts(input, length);
    deliver(
        scene_index(groups, width, height, offset, start, end),
        &mut *out,
    )
}

pub(super) fn scene_index(
    groups: &[u8],
    width: u32,
    height: u32,
    offset: u32,
    start: f64,
    end: f64,
) -> Result<Vec<u8>> {
    if width == 0
        || height == 0
        || !start.is_finite()
        || !end.is_finite()
        || start < 0.
        || start as f32 >= end as f32
        || end > 10_000_000.
    {
        Err("invalid Hook canvas or clock")
    } else {
        let budget = (u64::from(width) * u64::from(height)).min(1920 * 1080) * 128;
        index_groups(
            Reader(groups),
            IndexSpec {
                width: width as usize,
                height: height as usize,
                size: 64,
                base: offset as usize,
                limit: 1024,
                budget: budget as i64,
                start,
                stop: end,
            },
        )
    }
}

/// # Safety
/// The arguments must identify one live buffer returned by kara_hook_index.
#[no_mangle]
pub unsafe extern "C" fn kara_free_bytes(ptr: *mut u8, length: usize) {
    drop(Box::from_raw(std::ptr::slice_from_raw_parts_mut(
        ptr, length,
    )));
}
