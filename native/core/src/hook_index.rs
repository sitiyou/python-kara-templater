//! Compile tile-local timelines into the shader's shared float texture.
use std::collections::HashMap;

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
    shared_commands: bool,
}

impl Records {
    fn add(&mut self, values: &[u32]) -> Result<u32> {
        self.offsets.address(self.base, &mut self.values, values)
    }

    // A particle entering or leaving changes the list but often leaves most
    // blocks intact. Keep small indexes (under 4 MiB) and short lists direct.
    // Negative counts tell the shader to read one block address per 8 commands.
    fn commands(&mut self, active: &[Event], scratch: &mut Vec<u32>) -> Result<u32> {
        const BLOCK: usize = 8;
        scratch.clear();
        if self.values.len() >= 1 << 20 && active.len() >= 2 * BLOCK {
            self.shared_commands = true;
            scratch.push((-(active.len() as f32)).to_bits());
            let mut block = [0; BLOCK];
            for chunk in active.chunks(BLOCK) {
                for (word, event) in block.iter_mut().zip(chunk) {
                    *word = (event.record as f32).to_bits();
                }
                let address = self.add(&block[..chunk.len()])?;
                scratch.push((address as f32).to_bits());
            }
        } else {
            scratch.push((active.len() as f32).to_bits());
            scratch.extend(active.iter().map(|e| (e.record as f32).to_bits()));
        }
        self.add(scratch)
    }
}

#[derive(Clone, Copy)]
struct Event {
    time: f64,
    order: i32,
    record: i32,
    planes: i32,
}

pub(super) struct TileCommand {
    pub(super) tile: u32,
    pub(super) record: u32,
    pub(super) planes: u32,
}

pub(super) struct TileIndex {
    width: usize,
    height: usize,
    cols: usize,
    start: f64,
    stop: f64,
    directory: Vec<u32>,
    tiles: Vec<(usize, Vec<Event>)>,
}

const TILE_SIZE: usize = 64;
const EMPTY: u32 = (-1f32).to_bits();

pub(super) struct SceneIndex {
    pub(super) root: u32,
    pub(super) words: Vec<u32>,
    pub(super) advisory: String,
    pub(super) shared_commands: bool,
}

type IndexResult = std::result::Result<SceneIndex, crate::portable_scene::Error>;

impl TileIndex {
    pub(super) fn new(width: u32, height: u32, start: f64, stop: f64) -> Result<Self> {
        if width == 0
            || height == 0
            || !start.is_finite()
            || !stop.is_finite()
            || start < 0.
            || start as f32 >= stop as f32
            || stop > 10_000_000.
        {
            return Err("invalid Hook canvas or clock");
        }
        let (width, height) = (width as usize, height as usize);
        let cols = width.div_ceil(TILE_SIZE);
        let rows = height.div_ceil(TILE_SIZE);
        let tile_count = cols
            .checked_mul(rows)
            .filter(|&n| n <= CAPACITY)
            .ok_or("hook data texture is full; export a shorter interval")?;
        Ok(Self {
            width,
            height,
            cols,
            start,
            stop,
            directory: vec![EMPTY; tile_count],
            tiles: Vec::new(),
        })
    }

    pub(super) fn add(
        &mut self,
        [lo, hi]: [f64; 2],
        order: u32,
        commands: &[TileCommand],
    ) -> Result<()> {
        let (lo, hi) = (lo + 0., hi + 0.);
        if !lo.is_finite() || !hi.is_finite() || lo < 0. || lo >= hi {
            return Err("invalid tile interval");
        }
        for &TileCommand {
            tile,
            record,
            planes,
        } in commands
        {
            let tile = tile as usize;
            let slot = self.directory.get_mut(tile).ok_or("tile outside grid")?;
            if *slot == EMPTY {
                *slot = self.tiles.len() as u32;
                self.tiles.push((tile, Vec::new()));
            }
            let events = &mut self.tiles[*slot as usize].1;
            events.push(Event {
                time: lo,
                order: order as i32,
                record: record as i32,
                planes: planes as i32,
            });
            if hi < self.stop {
                events.push(Event {
                    time: hi,
                    order: order as i32,
                    record: -1,
                    planes: 0,
                });
            }
        }
        Ok(())
    }

    pub(super) fn finish(self, base: usize) -> IndexResult {
        let Self {
            width,
            height,
            cols,
            start,
            mut directory,
            mut tiles,
            ..
        } = self;
        if base >= CAPACITY || directory.len() > CAPACITY - base {
            return Err("hook data texture is full; export a shorter interval".into());
        }
        tiles.sort_unstable_by_key(|(tile, _)| *tile);
        let mut work = HashMap::<u64, i128, FxBuildHasher>::default();
        let mut tile_peak = (0, 0., 0);
        let mut records = Records {
            base,
            values: Vec::new(),
            offsets: Pool::default(),
            shared_commands: false,
        };
        let mut active = Vec::<Event>::new();
        let mut track = Vec::new();
        let mut commands = Vec::new();
        for (tile, mut events) in tiles {
            directory[tile] = EMPTY;
            events.sort_unstable_by(|a, b| {
                a.time
                    .to_bits()
                    .cmp(&b.time.to_bits())
                    .then(a.order.cmp(&b.order))
                    .then(a.record.cmp(&b.record))
            });
            let area = TILE_SIZE.min(width - tile % cols * TILE_SIZE) as i128
                * TILE_SIZE.min(height - tile / cols * TILE_SIZE) as i128;
            active.clear();
            track.clear();
            track.extend_from_slice(&[0, (start as f32).to_bits(), EMPTY]);
            let mut count = 0i64;
            for group in events.chunk_by(|a, b| a.time == b.time) {
                let time = group[0].time;
                let prev = count;
                let mut idx = 0;
                let mut changed = false;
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
                            changed |= active[i].record != event.record;
                            if event.record < 0 {
                                active.remove(i);
                            } else {
                                active[i] = event;
                            }
                        }
                        Err(i) if event.record >= 0 => {
                            active.insert(i, event);
                            changed = true;
                        }
                        _ => {}
                    }
                    count += i64::from(event.planes);
                }
                if count != prev {
                    // The clock is nonnegative and +0 is normalized on insertion.
                    *work.entry(time.to_bits()).or_default() += i128::from(count - prev) * area;
                }
                if count > tile_peak.0 {
                    tile_peak = (count, time, tile);
                }
                if !changed {
                    continue;
                }
                let addr = if active.is_empty() {
                    EMPTY
                } else {
                    (records.commands(&active, &mut commands)? as f32).to_bits()
                };
                if time == start {
                    *track.last_mut().unwrap() = addr;
                } else if track.last() != Some(&addr) {
                    track.extend([(time as f32).to_bits(), addr]);
                }
            }
            if track.len() > 3 || track[2] != EMPTY {
                track[0] = (((track.len() - 1) / 2) as f32).to_bits();
                directory[tile] = (records.add(&track)? as f32).to_bits();
            }
        }
        let mut total = 0;
        let mut frame_peak = (0, 0.);
        let mut times: Vec<_> = work.into_iter().collect();
        times.sort_unstable_by_key(|(time, _)| *time);
        for (time, delta) in times {
            total += delta;
            if total > frame_peak.0 {
                frame_peak = (total, f64::from_bits(time));
            }
        }
        // These estimates can flag expensive rendering without predicting a device's frame rate.
        let reference = (width as i128 * height as i128).min(1920 * 1080) * 128;
        let (frame_work, frame_time) = frame_peak;
        let (tile_planes, tile_time, tile) = tile_peak;
        let mut details = Vec::new();
        if frame_work > reference {
            details.push(format!("Estimated frame work peaks at {frame_time:.3}s ({frame_work} versus a reference of {reference})."));
        }
        if tile_planes > 1024 {
            details.push(format!("Tile {tile} peaks at {tile_time:.3}s ({tile_planes} coverage planes versus a reference of 1024)."));
        }
        let advisory = if details.is_empty() {
            String::new()
        } else {
            format!("Hook rendering may be slow. {} Actual performance depends on the renderer and device.", details.join(" "))
        };
        let root = records.add(&directory)?;
        Ok(SceneIndex {
            root,
            words: records.values,
            shared_commands: records.shared_commands,
            advisory,
        })
    }
}

/// # Safety
/// The arguments must identify one live buffer returned by kara_hook_index.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kara_free_bytes(ptr: *mut u8, length: usize) {
    let buffer = std::ptr::slice_from_raw_parts_mut(ptr, length);
    drop(unsafe { Box::from_raw(buffer) });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn command_blocks_preserve_order_and_reuse_unchanged_runs() {
        let mut records = Records {
            base: 7,
            values: vec![],
            offsets: Pool::default(),
            shared_commands: false,
        };
        let mut events: Vec<_> = (0..19)
            .map(|i| Event { time: 0., order: i, record: 100 + i, planes: 1 })
            .collect();
        let mut scratch = Vec::new();
        records.commands(&events, &mut scratch).unwrap();
        assert!(!records.shared_commands);
        assert_eq!(scratch.len(), 20);
        records.values.resize(1 << 20, 0);
        records.commands(&events, &mut scratch).unwrap();
        let before = scratch.clone();
        events[9].record = 700;
        records.commands(&events, &mut scratch).unwrap();
        assert!(records.shared_commands);
        assert_eq!(scratch.len(), 4);
        assert_eq!(scratch[0], (-19f32).to_bits());
        assert_eq!(before[1], scratch[1]);
        assert_ne!(before[2], scratch[2]);
        assert_eq!(before[3], scratch[3]);
        for (i, event) in events.iter().enumerate() {
            let block = f32::from_bits(scratch[1 + i / 8]) as usize;
            let word = records.values[block - records.base + i % 8];
            assert_eq!(f32::from_bits(word) as i32, event.record);
        }
    }
}
