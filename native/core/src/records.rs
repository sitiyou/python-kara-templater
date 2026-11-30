//! Intern f32 records by their exact stored bits and relocation signature.
use hashbrown::{hash_table::Entry, HashTable};
use std::{
    collections::HashMap,
    hash::{BuildHasher, Hasher},
    slice,
};

const FX_SEED: u64 = 0x517cc1b727220a95;

#[derive(Default, Clone, Copy)]
pub(crate) struct FxHasher(u64);

impl FxHasher {
    #[inline]
    fn add(&mut self, v: u64) {
        self.0 = (self.0.rotate_left(5) ^ v).wrapping_mul(FX_SEED);
    }
}

impl Hasher for FxHasher {
    #[inline]
    fn finish(&self) -> u64 {
        self.0
    }
    #[inline]
    fn write(&mut self, mut bytes: &[u8]) {
        while bytes.len() >= 8 {
            let (head, tail) = bytes.split_at(8);
            self.add(u64::from_ne_bytes(head.try_into().unwrap()));
            bytes = tail;
        }
        if bytes.len() >= 4 {
            let (head, tail) = bytes.split_at(4);
            self.add(u64::from(u32::from_ne_bytes(head.try_into().unwrap())));
            bytes = tail;
        }
        for &b in bytes {
            self.add(u64::from(b));
        }
    }
    #[inline]
    fn write_u32(&mut self, i: u32) {
        self.add(u64::from(i));
    }
    #[inline]
    fn write_u64(&mut self, i: u64) {
        self.add(i);
    }
    #[inline]
    fn write_usize(&mut self, i: usize) {
        self.add(i as u64);
    }
}

#[derive(Default, Clone, Copy)]
pub(crate) struct FxBuildHasher;

impl BuildHasher for FxBuildHasher {
    type Hasher = FxHasher;
    #[inline]
    fn build_hasher(&self) -> FxHasher {
        FxHasher(0)
    }
}

#[inline]
fn hash_u32s(record: &[u32]) -> u64 {
    let mut h = FxHasher(record.len() as u64);
    let mut chunks = record.chunks_exact(2);
    for pair in &mut chunks {
        h.add(u64::from(pair[0]) | (u64::from(pair[1]) << 32));
    }
    if let [last] = chunks.remainder() {
        h.add(u64::from(*last));
    }
    h.0
}

pub(super) const CAPACITY: usize = 2048 * 8192 * 4;

pub(super) fn append(
    base: usize,
    values: &mut Vec<u32>,
    record: &[u32],
) -> Result<usize, &'static str> {
    let end = base + values.len();
    // A float cannot represent every integer above 2^24. Four-word alignment
    // keeps references and their shader tags representable to texture capacity.
    let start = if end >= (1 << 24) - 4 {
        end.next_multiple_of(4)
    } else {
        end
    };
    if start + record.len() > CAPACITY {
        return Err("hook data texture is full; export a shorter interval");
    }
    values.resize(start - base, 0);
    values.extend_from_slice(record);
    Ok(start)
}

/// The texture already owns these words. Index its append-only storage directly
/// so interning a new record never allocates or copies a second set of words.
#[derive(Default)]
pub(super) struct Pool {
    slots: HashTable<Location>,
}

struct Location {
    hash: u64,
    offset: u32,
    len: u32,
}

impl Pool {
    fn intern(
        &mut self,
        base: usize,
        values: &mut Vec<u32>,
        record: &[u32],
    ) -> Result<(u32, bool), &'static str> {
        let hash = hash_u32s(record);
        let entry = self.slots.entry(
            hash,
            |slot| {
                let first = slot.offset as usize;
                slot.hash == hash && &values[first..first + slot.len as usize] == record
            },
            |slot| slot.hash,
        );
        match entry {
            Entry::Occupied(e) => Ok((base as u32 + e.get().offset, false)),
            Entry::Vacant(e) => {
                let address = append(base, values, record)?;
                e.insert(Location {
                    hash,
                    offset: (address - base) as u32,
                    len: record.len() as u32,
                });
                Ok((address as u32, true))
            }
        }
    }
    pub(super) fn address(
        &mut self,
        base: usize,
        values: &mut Vec<u32>,
        record: &[u32],
    ) -> Result<u32, &'static str> {
        self.intern(base, values, record)
            .map(|(address, _)| address)
    }
}

#[derive(Default)]
struct Pools {
    plain: Pool,
    typed: HashMap<Box<[u8]>, Pool>,
}

pub struct Table {
    base: usize,
    pub(super) values: Vec<u32>,
    pub(super) strokes: Vec<super::draws::FixedStroke>,
    pools: [Pools; 2],
    sites: [Vec<u32>; 6],
}

impl Table {
    // Final link step after all records have been interned.
    pub(super) fn remap_materials(&mut self, mapping: &[u32]) {
        for &site in &self.sites[5] {
            let value = &mut self.values[site as usize - self.base];
            *value = (mapping[f32::from_bits(*value) as usize] as f32).to_bits();
        }
    }
    pub(super) fn new(base: usize) -> Self {
        Self {
            base,
            values: Vec::new(),
            strokes: Vec::new(),
            pools: Default::default(),
            sites: Default::default(),
        }
    }
    pub(super) fn add(
        &mut self,
        record: &[u32],
        tags: &[u8],
        material: bool,
    ) -> Result<u32, &'static str> {
        let tags = if tags.iter().all(|&k| k == 0) {
            &[]
        } else {
            tags
        };
        let pools = &mut self.pools[material as usize];
        let pool = if tags.is_empty() {
            &mut pools.plain
        } else {
            if !pools.typed.contains_key(tags) {
                pools.typed.insert(tags.into(), Pool::default());
            }
            pools.typed.get_mut(tags).unwrap()
        };
        let (address, inserted) = pool.intern(self.base, &mut self.values, record)?;
        if !inserted {
            return Ok(address);
        }
        for (i, &kind) in tags.iter().enumerate() {
            if kind != 0 {
                self.sites[kind as usize - 1].push(address + i as u32);
            }
        }
        if material {
            self.sites[5].push(address);
        }
        Ok(address)
    }
}

#[no_mangle]
pub extern "C" fn kara_records_new(base: u32) -> *mut Table {
    if base as usize > CAPACITY {
        return std::ptr::null_mut();
    }
    Box::into_raw(Box::new(Table::new(base as usize)))
}

/// # Safety
/// table is uniquely borrowed. words is a four-byte aligned float record,
/// and if typed is nonzero, tags contains one relocation kind per word.
#[no_mangle]
pub unsafe extern "C" fn kara_records_add(
    table: *mut Table,
    words: *const u32,
    n: usize,
    tags: *const u8,
    typed: u32,
    material: u32,
) -> i32 {
    let record = if n == 0 {
        &[]
    } else {
        slice::from_raw_parts(words, n)
    };
    let kinds = if typed == 0 || n == 0 {
        &[][..]
    } else {
        slice::from_raw_parts(tags, n)
    };
    if kinds.iter().any(|&k| k > 5) {
        return -2;
    }
    (&mut *table)
        .add(record, kinds, material != 0)
        .map_or(-1, |a| a as i32)
}

/// # Safety
/// table is live. Returns a borrowed word array valid until the next add or
/// release. Section zero contains float bits; sections 1..6 hold relocation sites.
#[no_mangle]
pub unsafe extern "C" fn kara_records_section(
    table: *const Table,
    section: u32,
    n: *mut usize,
) -> *const u32 {
    let t = &*table;
    let values = match section {
        0 => &t.values,
        1..=6 => &t.sites[section as usize - 1],
        _ => {
            *n = 0;
            return std::ptr::null();
        }
    };
    *n = values.len();
    values.as_ptr()
}

/// # Safety
/// Release a live table exactly once, after its borrows have ended.
#[no_mangle]
pub unsafe extern "C" fn kara_records_free(table: *mut Table) {
    drop(Box::from_raw(table));
}

/// # Safety
/// table is live and uniquely borrowed. references contains the four signed
/// record addresses for stops, feather, custom paint and material invocations.
#[no_mangle]
pub unsafe extern "C" fn kara_plane_paint(
    table: *mut Table,
    color: u32,
    kind: u32,
    opacity: f64,
    references: *const [i32; 4],
    flags: u32,
) -> i32 {
    plane_paint(&mut *table, color, kind, opacity, *references, flags).map_or(-1, |n| n as i32)
}

pub(super) fn plane_paint(
    table: &mut Table,
    color: u32,
    kind: u32,
    opacity: f64,
    references: [i32; 4],
    flags: u32,
) -> Result<u32, &'static str> {
    let [stops, feather, custom, material] = references;
    let channel = |shift: u32| (((color >> shift) & 255) as f32 / 255.).to_bits();
    let word = |v: i32| (v as f32).to_bits();
    let fields = [
        channel(24),
        channel(16),
        channel(8),
        ((255 - (color & 255)) as f32 / 255.).to_bits(),
        word(stops),
        word((flags & 1) as i32),
        word(((flags >> 1) & 1) as i32),
        word(feather),
        word(custom),
        (kind as f32).to_bits(),
        (opacity as f32).to_bits(),
        word(material),
    ];
    let len = if flags & 4 != 0 { 12 } else { 11 };
    let mut tags = [0; 12];
    if flags & 8 != 0 {
        for (i, address) in [(4, stops), (7, feather), (8, custom), (11, material)] {
            tags[i] = u8::from(address >= 0);
        }
    }
    table.add(&fields[..len], &tags[..len], false)
}
