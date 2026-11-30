//! Continuous rectangle tracks, hard resets and conservative visibility windows.
pub(crate) mod edit;
mod glyph_paint;
use crate::packed;
mod wipe;
use super::{hook_index::Reader, records::Table, timeline::seconds};
use serde::Deserialize;
pub(crate) use wipe::WipePath;

type Key = (f64, [f64; 4]);
type Result<T> = std::result::Result<T, &'static str>;
fn bits(v: f64) -> u32 {
    (v as f32).to_bits()
}

fn read_keys(bytes: &[u8]) -> Result<Vec<Key>> {
    if bytes.len() % 40 != 0 {
        return Err("invalid rectangle track length");
    }
    let mut r = Reader(bytes);
    let mut keys = Vec::with_capacity(bytes.len() / 40);
    while !r.0.is_empty() {
        keys.push((r.time()?, [r.time()?, r.time()?, r.time()?, r.time()?]));
    }
    Ok(keys)
}

// Distinct consecutive keys interpolate. At a reset, left and right queries
// select the two authored values at that instant.
fn bounds_at(keys: &[[f64; 5]], mut t: f64, before: bool) -> [f64; 4] {
    let nearest = keys.partition_point(|k| k[0] < t);
    for k in &keys[nearest.saturating_sub(1)..(nearest + 1).min(keys.len())] {
        if t == seconds(k[0]) {
            t = k[0];
            break;
        }
    }
    let i = keys.partition_point(|k| if before { k[0] < t } else { k[0] <= t });
    if i == 0 || i == keys.len() {
        return keys[i.saturating_sub(1)][1..].try_into().unwrap();
    }
    let a = keys[i - 1];
    let b = keys[i];
    let p = (t - a[0]) / (b[0] - a[0]);
    std::array::from_fn(|j| a[j + 1] + (b[j + 1] - a[j + 1]) * p)
}

#[derive(Default)]
struct KeyOrder {
    previous: Option<f64>,
    earlier: Option<f64>,
}

impl KeyOrder {
    fn check(&mut self, t: f64, [l, top, r, b]: [f64; 4]) -> i32 {
        if ![t, l, top, r, b].iter().all(|v| v.is_finite()) {
            return 2;
        }
        if l > r || top > b {
            return 3;
        }
        if self.previous.is_some_and(|prev| t < prev) {
            return 4;
        }
        if self.earlier == Some(t) {
            return 5;
        }
        self.earlier = self.previous;
        self.previous = Some(t);
        0
    }
}

/// # Safety
/// keys spans n little-endian records of five doubles.
#[no_mangle]
pub unsafe extern "C" fn kara_validate_rectangles(keys: *const u8, n: usize) -> i32 {
    if n == 0 {
        return 1;
    }
    validate_rectangles(&packed::records(std::slice::from_raw_parts(keys, n * 40)))
}

pub(crate) fn validate_rectangles(keys: &[[f64; 5]]) -> i32 {
    if keys.is_empty() {
        return 1;
    }
    let mut order = KeyOrder::default();
    for &[t, l, top, r, b] in keys {
        let status = order.check(t, [l, top, r, b]);
        if status != 0 {
            return status;
        }
    }
    0
}

/// # Safety
/// keys spans n validated little-endian records of five doubles and out holds four doubles.
#[no_mangle]
pub unsafe extern "C" fn kara_rectangle_at(
    keys: *const u8,
    n: usize,
    t: f64,
    before: u32,
    out: *mut [f64; 4],
) -> i32 {
    if n == 0 || !t.is_finite() {
        return -1;
    }
    let keys = packed::records(std::slice::from_raw_parts(keys, n * 40));
    *out = bounds_at(&keys, t, before != 0);
    0
}

fn vertical_extent(edges: impl Iterator<Item = [f64; 2]>) -> [f64; 2] {
    edges.fold(
        [f64::INFINITY, f64::NEG_INFINITY],
        |[lo, hi], [top, bottom]| [lo.min(top), hi.max(bottom)],
    )
}

/// # Safety
/// keys spans n validated little-endian rectangle records and out holds two doubles.
#[no_mangle]
pub unsafe extern "C" fn kara_rectangle_rows(keys: *const u8, n: usize, out: &mut [f64; 2]) {
    let keys = packed::records::<5>(std::slice::from_raw_parts(keys, n * 40));
    *out = vertical_extent(keys.iter().map(|k| [k[2], k[4]]));
}

fn track(
    table: &mut Table,
    keys: &[Key],
    origin: f64,
    edge: Option<usize>,
    local: u8,
) -> Result<u32> {
    if keys.is_empty() {
        return Err("empty rectangle track");
    }
    let mut data = vec![bits(keys.len() as f64)];
    let mut tags = vec![0];
    for (t, rect) in keys {
        let value = match edge {
            None => (table.add(&rect.map(bits), &[], false)? as f32).to_bits(),
            Some(i) => bits(*rect.get(i).ok_or("invalid rectangle edge")?),
        };
        data.extend([bits(origin + t), value]);
        tags.extend([0, if edge.is_none() { local } else { 0 }]);
    }
    table.add(&data, &tags, false)
}

pub(crate) fn wipe_partition(a: &[[f64; 5]], b: &[[f64; 5]]) -> i32 {
    if a.is_empty() || a.len() != b.len() {
        return -1;
    }
    let full = [-65536., -65536., 65536., 65536.];
    for edge in 0..4 {
        let opposite = (edge + 2) % 4;
        if a.iter().zip(b.iter()).all(|(a, b)| {
            a[0] == b[0]
                && a[1 + opposite] == b[1 + edge]
                && (0..4).all(|j| {
                    (j == opposite || a[1 + j] == full[j]) && (j == edge || b[1 + j] == full[j])
                })
        }) {
            return edge as i32;
        }
    }
    -1
}

/// Return the shared directed edge when two local rectangle tracks partition a glyph.
/// # Safety
/// Both buffers span count little-endian rectangle records.
#[no_mangle]
pub unsafe extern "C" fn kara_wipe_partition(a: *const u8, b: *const u8, count: usize) -> i32 {
    if count == 0 {
        return -1;
    }
    let a = packed::records::<5>(std::slice::from_raw_parts(a, count * 40));
    let b = packed::records::<5>(std::slice::from_raw_parts(b, count * 40));
    wipe_partition(&a, &b)
}

fn visible(keys: &[Key], origin: f64, first: f64, last: f64) -> Vec<[f64; 2]> {
    let mut windows = Vec::<[f64; 2]>::new();
    let Some(&(_, mut rect)) = keys.first() else {
        return vec![[first, last]];
    };
    let mut time = first;
    let end_rect = keys.last().unwrap().1;
    for (next, bounds) in keys
        .iter()
        .map(|(t, b)| (seconds(origin + t), *b))
        .chain([(last, end_rect)])
    {
        let lo = time.clamp(first, last);
        let hi = next.clamp(first, last);
        if lo < hi
            && (rect[0] != rect[2] || bounds[0] != bounds[2])
            && (rect[1] != rect[3] || bounds[1] != bounds[3])
        {
            match windows.last_mut() {
                Some(w) if w[1] == lo => w[1] = hi,
                _ => windows.push([lo, hi]),
            }
        }
        time = next;
        rect = bounds;
    }
    windows
}

#[derive(Default, Deserialize)]
#[serde(rename_all = "lowercase")]
enum Space {
    #[default]
    Screen,
    Local,
}

#[derive(Deserialize)]
struct ClipInput {
    bounds: [f64; 4],
    #[serde(default)]
    space: Space,
    keys: Option<Vec<Key>>,
    projection: Option<[f64; 2]>,
    highlight: Option<crate::highlights::timed::Strip>,
}

#[derive(Deserialize)]
#[serde(try_from = "ClipInput")]
pub(super) struct Clip {
    bounds: [f64; 4],
    space: Space,
    keys: Vec<Key>,
    projection: Option<[f64; 2]>,
}

impl TryFrom<ClipInput> for Clip {
    type Error = &'static str;

    fn try_from(input: ClipInput) -> Result<Self> {
        let keys = match (input.keys, input.highlight) {
            (Some(_), Some(_)) => return Err("highlight clip cannot also supply keys"),
            (_, Some(_)) if !matches!(input.space, Space::Local) => {
                return Err("highlight clip needs local coordinates")
            }
            (_, Some(strip)) => strip.keys()?,
            (keys, None) => keys.unwrap_or_default(),
        };
        Ok(Self {
            bounds: input.bounds,
            space: input.space,
            keys,
            projection: input.projection,
        })
    }
}
impl Clip {
    pub(crate) fn load_keys(&mut self, data: &[u8]) -> Result<()> {
        if data.is_empty() || !self.keys.is_empty() {
            return Err("invalid or duplicate packed rectangle track");
        }
        self.keys = read_keys(data)?;
        self.validate()
    }

    pub(crate) fn from_records_with_bounds(
        bounds: [f64; 4],
        records: &[[f64; 5]],
        projection: Option<[f64; 2]>,
    ) -> Self {
        Self {
            bounds,
            space: Space::Local,
            keys: records
                .iter()
                .map(|&[t, l, top, r, b]| (t, [l, top, r, b]))
                .collect(),
            projection,
        }
    }

    pub(crate) fn local_keys(keys: Vec<Key>) -> Result<Self> {
        let clip = Self {
            bounds: [0., 0., 1., 1.],
            space: Space::Local,
            keys,
            projection: None,
        };
        clip.validate()?;
        Ok(clip)
    }

    pub(crate) fn band_strip(
        keys: &[[f64; 3]],
        interval: [f64; 2],
        rows: [f64; 2],
        slope: f64,
        pivot: f64,
        origin: f64,
    ) -> Self {
        Self {
            bounds: [0., rows[0], 1., rows[1]],
            space: Space::Local,
            keys: keys
                .iter()
                .map(|&[t, x, per_px]| {
                    (
                        t - origin,
                        crate::scanline::strips::rectangle(x, per_px, interval, rows),
                    )
                })
                .collect(),
            projection: (slope != 0.).then_some([slope, pivot]),
        }
    }
    pub fn validate(&self) -> Result<()> {
        if self.projection.is_some() && !matches!(self.space, Space::Local) {
            return Err("clip projection requires local coordinates");
        }
        let [l, t, r, b] = self.bounds;
        if r <= l || b <= t {
            return Err("clip must have positive width and height");
        }
        let mut order = KeyOrder::default();
        for &(at, bounds) in &self.keys {
            if order.check(at, bounds) != 0 {
                return Err("invalid rectangle keyframes");
            }
        }
        Ok(())
    }
    pub fn windows(&self, origin: f64, first: f64, last: f64) -> Vec<[f64; 2]> {
        visible(&self.keys, origin, first, last)
    }
    pub fn rows(&self) -> Option<[f64; 2]> {
        if matches!(self.space, Space::Screen) {
            return None;
        }
        let [lo, hi] = if self.keys.is_empty() {
            [self.bounds[1], self.bounds[3]]
        } else {
            vertical_extent(self.keys.iter().map(|(_, b)| [b[1], b[3]]))
        };
        Some([f64::from(lo as f32).floor(), f64::from(hi as f32).ceil()])
    }
    pub(crate) fn encode_ancestor(&self, out: &mut Vec<u8>, origin: f64) -> Result<()> {
        self.validate()?;
        if !matches!(self.space, Space::Screen) {
            return Err("group clips use screen coordinates");
        }
        self.write_track(out, origin);
        Ok(())
    }
    pub fn encode_wipe(&self, out: &mut Vec<u8>, origin: f64, edge: u32) -> Result<()> {
        if edge > 3 || self.keys.is_empty() || !matches!(self.space, Space::Local) {
            return Err("a two-color wipe requires a keyed local rectangle and an edge in 0..3");
        }
        out.extend((4 + 2 * edge + u32::from(self.projection.is_some())).to_le_bytes());
        self.write_track(out, origin);
        if let Some(axis) = self.projection {
            for v in axis {
                out.extend(v.to_le_bytes());
            }
        }
        Ok(())
    }

    pub fn encode(&self, out: &mut Vec<u8>, origin: f64) {
        let kind = if self.projection.is_some() {
            3u32
        } else {
            1 + u32::from(matches!(self.space, Space::Local))
        };
        out.extend(kind.to_le_bytes());
        self.write_track(out, origin);
        if let Some(projection) = self.projection {
            for v in projection {
                out.extend(v.to_le_bytes());
            }
        }
    }
    fn write_track(&self, out: &mut Vec<u8>, origin: f64) {
        for v in self.bounds {
            out.extend(v.to_le_bytes());
        }
        out.extend(origin.to_le_bytes());
        out.extend((self.keys.len() as u32).to_le_bytes());
        for (time, bounds) in &self.keys {
            out.extend(time.to_le_bytes());
            for v in bounds {
                out.extend(v.to_le_bytes());
            }
        }
    }
}

/// The track is interned before motion bindings. The base rectangle follows
/// the transform in the canonical float texture.
pub(super) struct Resolved {
    pub base: Option<[u32; 5]>,
    pub band: Option<u32>,
    pub wipe_edge: Option<usize>,
    pub track: i32,
    pub projection: Option<[u32; 2]>,
}
impl Default for Resolved {
    fn default() -> Self {
        Self {
            base: None,
            band: None,
            wipe_edge: None,
            track: -1,
            projection: None,
        }
    }
}
pub(super) fn read(table: &mut Table, r: &mut Reader, local: u8) -> Result<Resolved> {
    let kind = r.u32()?;
    if kind == 0 {
        return Ok(Resolved::default());
    }
    if matches!(kind, 12 | 13) {
        let band = crate::draws::bands::track(table, r, local)?;
        return Ok(Resolved {
            band: Some(band),
            projection: if kind == 13 {
                Some([bits(r.time()?), bits(r.time()?)])
            } else {
                None
            },
            ..Default::default()
        });
    }
    if kind > 16 {
        return Err("invalid clip space");
    }
    let wipe_edge = (4..12).contains(&kind).then(|| ((kind - 4) / 2) as usize);
    let base = [
        bits(r.time()?),
        bits(r.time()?),
        bits(r.time()?),
        bits(r.time()?),
        bits(f64::from(!matches!(kind, 1 | 16))),
    ];
    let origin = r.time()?;
    let n = r.u32()? as usize;
    let addr = if n == 0 {
        -1
    } else {
        let keys = read_keys(r.take(n.checked_mul(40).ok_or("invalid rectangle track length")?)?)?;
        track(table, &keys, origin, wipe_edge, local)? as i32
    };
    let projection = if matches!(kind, 3 | 5 | 7 | 9 | 11 | 15 | 16) {
        Some([bits(r.time()?), bits(r.time()?)])
    } else {
        None
    };
    Ok(Resolved {
        band: None,
        base: (wipe_edge.is_none() && !matches!(kind, 14 | 15)).then_some(base),
        wipe_edge,
        track: addr,
        projection,
    })
}

pub(super) fn ancestors(table: &mut Table, r: &mut Reader, local: u8) -> Result<i32> {
    let n = r.u32()?;
    if n == 0 {
        return Ok(-1);
    }
    let mut masks = vec![(n as f32).to_bits()];
    let mut tags = vec![0];
    for _ in 0..n {
        let base = [
            bits(r.time()?),
            bits(r.time()?),
            bits(r.time()?),
            bits(r.time()?),
        ];
        let base = table.add(&base, &[], false)?;
        let origin = r.time()?;
        let count = r.u32()? as usize;
        let animated = if count == 0 {
            -1
        } else {
            let keys = read_keys(
                r.take(
                    count
                        .checked_mul(40)
                        .ok_or("invalid rectangle track length")?,
                )?,
            )?;
            track(table, &keys, origin, None, local)? as i32
        };
        let mask = table.add(
            &[(base as f32).to_bits(), (animated as f32).to_bits()],
            &[local, if animated >= 0 { local } else { 0 }],
            false,
        )?;
        masks.push((mask as f32).to_bits());
        tags.push(local);
    }
    Ok(table.add(&masks, &tags, false)? as i32)
}

/// # Safety
/// table is uniquely borrowed. ptr spans len bytes of f64 time and rectangle keys.
#[no_mangle]
pub unsafe extern "C" fn kara_clip_track(
    table: *mut Table,
    ptr: *const u8,
    len: usize,
    origin: f64,
    edge: i32,
    local: u32,
) -> i32 {
    read_keys(std::slice::from_raw_parts(ptr, len))
        .and_then(|keys| {
            track(
                &mut *table,
                &keys,
                origin,
                usize::try_from(edge).ok(),
                u8::from(local != 0),
            )
        })
        .map_or_else(
            |e| {
                if e.starts_with("hook data texture") {
                    -1
                } else {
                    -2
                }
            },
            |id| id as i32,
        )
}

/// # Safety
/// ptr spans len bytes of f64 keys; out receives the result byte length.
/// Free returned half-open windows with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_clip_windows(
    ptr: *const u8,
    len: usize,
    origin: f64,
    first: f64,
    last: f64,
    out: *mut usize,
) -> *mut u8 {
    *out = 0;
    if !origin.is_finite() || !first.is_finite() || !last.is_finite() || first > last {
        return std::ptr::null_mut();
    }
    let Ok(keys) = read_keys(std::slice::from_raw_parts(ptr, len)) else {
        return std::ptr::null_mut();
    };
    let mut bytes = Vec::new();
    for window in visible(&keys, origin, first, last) {
        for v in window {
            bytes.extend(v.to_le_bytes());
        }
    }
    *out = bytes.len();
    Box::into_raw(bytes.into_boxed_slice()) as *mut u8
}

/// # Safety
/// ptr spans count aligned doubles and out receives the size of an owned
/// little-endian (local time, signed front) table. Free it with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_lyric_wipe_front(
    ptr: *const f64,
    count: usize,
    flags: u32,
    out: &mut usize,
) -> *mut u8 {
    let input = std::slice::from_raw_parts(ptr, count);
    crate::scanline::encoded(
        WipePath::paint_front(input, flags).map(|v| v.into_iter().flatten()),
        out,
    )
}
