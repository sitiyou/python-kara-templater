//! Script-space gradient records for fill and outline planes.
pub(crate) mod ramp;
use super::{hook_index::Reader, records::Table};
use serde::Deserialize;

#[derive(Clone, Copy, Default, Deserialize, PartialEq)]
#[serde(rename_all = "lowercase")]
pub(crate) enum Axis {
    #[default]
    X,
    Y,
}
#[derive(Clone, Copy, Default, Deserialize, PartialEq)]
#[serde(rename_all = "lowercase")]
enum Space {
    #[default]
    Screen,
    Local,
}
type Stop = (f64, [u8; 3]);
#[derive(Clone, Deserialize, PartialEq)]
pub(super) struct Gradient {
    fill: Option<Vec<Stop>>,
    outline: Option<Vec<Stop>>,
    #[serde(default)]
    axis: Axis,
    #[serde(default)]
    space: Space,
}
impl Gradient {
    pub(crate) fn local(axis: Axis, fill: Option<Vec<Stop>>, outline: Option<Vec<Stop>>) -> Self {
        Self {
            axis,
            fill,
            outline,
            space: Space::Local,
        }
    }
    pub(super) fn validate(&self) -> Result<(), &'static str> {
        if self.fill.is_none() && self.outline.is_none() {
            return Err("gradient requires a fill or outline ramp");
        }
        for stops in [&self.fill, &self.outline].into_iter().flatten() {
            if stops.len() < 2 || stops.windows(2).any(|w| w[0].0 >= w[1].0) {
                return Err("gradient needs at least two strictly ordered stops");
            }
        }
        Ok(())
    }
    pub(super) fn write(&self, kind: u32, buf: &mut Vec<u8>) -> bool {
        let flags = u32::from(matches!(self.space, Space::Screen))
            | u32::from(matches!(self.axis, Axis::Y)) << 1;
        buf.extend(flags.to_le_bytes());
        let stops = match kind {
            0 => self.fill.as_ref(),
            1 => self.outline.as_ref(),
            _ => None,
        };
        buf.extend((stops.map_or(0, Vec::len) as u32).to_le_bytes());
        for &(pos, [r, g, b]) in stops.into_iter().flatten() {
            buf.extend(pos.to_le_bytes());
            buf.extend([r, g, b, 0]);
        }
        stops.is_some()
    }
}
pub(super) fn record(table: &mut Table, r: &mut Reader, count: u32) -> Result<i32, &'static str> {
    if count == 0 {
        return Ok(-1);
    }
    if count < 2 {
        return Err("gradient needs at least two strictly ordered stops");
    }
    let mut data = Reader(
        r.take(
            (count as usize)
                .checked_mul(12)
                .ok_or("invalid gradient stop count")?,
        )?,
    );
    let mut words = vec![(count as f32).to_bits()];
    let mut previous = f64::NEG_INFINITY;
    for _ in 0..count {
        let pos = data.time()?;
        if pos <= previous {
            return Err("gradient needs strictly ordered stops");
        }
        previous = pos;
        words.push((pos as f32).to_bits());
        for &v in &data.take(4)?[..3] {
            words.push((f32::from(v) / 255.).to_bits());
        }
    }
    table.add(&words, &[], false).map(|id| id as i32)
}
pub(super) fn read(table: &mut Table, r: &mut Reader) -> Result<(u32, i32), &'static str> {
    let flags = r.u32()?;
    if flags > 3 {
        return Err("invalid gradient coordinates");
    }
    let count = r.u32()?;
    Ok((flags, record(table, r, count)?))
}
/// Waiting-side color or gradient and optional core strip of a fused wipe.
pub(super) fn wipe_paint(
    table: &mut Table,
    r: &mut Reader,
    local: u8,
) -> Result<i32, &'static str> {
    let rgb = |c: u32| [24, 16, 8].map(|s| (((c >> s) & 255u32) as f32 / 255.).to_bits());
    let [red, green, blue] = rgb(r.u32()?);
    let width = r.time()?;
    let core = if r.u32()? == 0 {
        -1
    } else {
        table.add(&rgb(r.u32()?), &[], false)? as i32
    };
    let (flags, stops) = read(table, r)?;
    let words = [
        red,
        green,
        blue,
        (width as f32).to_bits(),
        (core as f32).to_bits(),
        (stops as f32).to_bits(),
        ((flags & 1) as f32).to_bits(),
        ((flags >> 1) as f32).to_bits(),
    ];
    let tags = [
        0,
        0,
        0,
        0,
        if core >= 0 { local } else { 0 },
        if stops >= 0 { local } else { 0 },
        0,
        0,
    ];
    Ok(table.add(&words, &tags, false)? as i32)
}

/// # Safety
/// table is live, ptr spans len bytes of f64 positions and four-byte colors.
#[no_mangle]
pub unsafe extern "C" fn kara_color_ramp(table: *mut Table, ptr: *const u8, len: usize) -> i32 {
    if len % 12 != 0 || len / 12 > u32::MAX as usize {
        return -1;
    }
    record(
        &mut *table,
        &mut Reader(std::slice::from_raw_parts(ptr, len)),
        (len / 12) as u32,
    )
    .unwrap_or(-1)
}
