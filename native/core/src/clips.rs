//! Continuous rectangle tracks, hard resets and conservative visibility windows.
mod wipe;
use super::{hook_index::Reader, records::Table, timeline::seconds};
use serde::Deserialize;
pub(crate) use wipe::WipePath;

type Key = (f64, [f64; 4]);
type Result<T> = std::result::Result<T, &'static str>;
fn bits(v: f64) -> u32 {
    (v as f32).to_bits()
}

#[derive(Clone, Copy, Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct FragmentClip {
    normal: [f32; 2],
    #[serde(default)]
    origin: [f32; 2],
    minimum: Option<f32>,
    maximum: Option<f32>,
}

impl FragmentClip {
    pub fn validate(self) -> Result<Self> {
        let finite = self.normal.into_iter()
            .chain(self.origin)
            .chain(self.minimum)
            .chain(self.maximum)
            .all(f32::is_finite);
        let ordered = match (self.minimum, self.maximum) {
            (None, None) => false,
            (Some(lo), Some(hi)) => lo < hi,
            _ => true,
        };
        if !finite || !ordered || self.normal == [0.; 2] {
            return Err("fragment clip requires finite coordinates, a nonzero normal and an ordered bound");
        }
        Ok(self)
    }

    pub fn address(self, table: &mut Table) -> Result<u32> {
        let [nx, ny] = self.normal;
        let [x, y] = self.origin;
        table.add(
            &[
                nx, ny, x, y,
                self.minimum.unwrap_or(f32::NEG_INFINITY),
                self.maximum.unwrap_or(f32::INFINITY),
            ].map(f32::to_bits),
            &[],
            false,
        )
    }
}

fn read_keys(bytes: &[u8]) -> Result<Vec<Key>> {
    if !bytes.len().is_multiple_of(40) {
        return Err("invalid rectangle track length");
    }
    let mut r = Reader(bytes);
    let mut keys = Vec::with_capacity(bytes.len() / 40);
    while !r.0.is_empty() {
        keys.push((r.time()?, [r.time()?, r.time()?, r.time()?, r.time()?]));
    }
    Ok(keys)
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




fn vertical_extent(edges: impl Iterator<Item = [f64; 2]>) -> [f64; 2] {
    edges.fold(
        [f64::INFINITY, f64::NEG_INFINITY],
        |[lo, hi], [top, bottom]| [lo.min(top), hi.max(bottom)],
    )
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



fn visible(
    keys: &[Key],
    origin: f64,
    first: f64,
    last: f64,
    ink: Option<[f64; 4]>,
) -> Vec<[f64; 2]> {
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
            && ink.is_none_or(|[l, t, r, b]| {
                l <= rect[2].max(bounds[2]) && r >= rect[0].min(bounds[0])
                    && t <= rect[3].max(bounds[3]) && b >= rect[1].min(bounds[1])
            })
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
        visible(&self.keys, origin, first, last, None)
    }

    pub fn ink_windows(
        &self,
        origin: f64,
        first: f64,
        last: f64,
        mut ink: [f64; 4],
    ) -> Vec<[f64; 2]> {
        if matches!(self.space, Space::Screen) {
            return self.windows(origin, first, last);
        }
        if let Some([slope, pivot]) = self.projection {
            let a = slope * (ink[1] - pivot);
            let b = slope * (ink[3] - pivot);
            ink[0] += a.min(b);
            ink[2] += a.max(b);
        }
        // Include shader edge bias and f32 conversion of geometry and clip keys.
        let pad = 0.01 + ink.into_iter().map(f64::abs).fold(0., f64::max) * 1e-6;
        ink[0] -= pad;
        ink[1] -= pad;
        ink[2] += pad;
        ink[3] += pad;
        visible(&self.keys, origin, first, last, Some(ink))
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



