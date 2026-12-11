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
pub(crate) type Stop = (f64, [u8; 4]);

#[derive(Clone, Copy, Deserialize)]
#[serde(untagged)]
pub(crate) enum StopColor {
    Rgb([u8; 3]),
    Rgba([u8; 4]),
}
impl StopColor {
    pub(crate) fn rgba(self) -> [u8; 4] {
        match self {
            Self::Rgb([r, g, b]) => [r, g, b, 255],
            Self::Rgba(rgba) => rgba,
        }
    }
}

fn read_stops<'de, D: serde::Deserializer<'de>>(de: D) -> Result<Option<Vec<Stop>>, D::Error> {
    let stops = Option::<Vec<(f64, StopColor)>>::deserialize(de)?;
    Ok(stops.map(|stops| stops.into_iter().map(|(pos, color)| (pos, color.rgba())).collect()))
}
#[derive(Clone, Deserialize, PartialEq)]
pub(super) struct Gradient {
    #[serde(default, deserialize_with = "read_stops")]
    pub(crate) fill: Option<Vec<Stop>>,
    #[serde(default, deserialize_with = "read_stops")]
    pub(crate) outline: Option<Vec<Stop>>,
    #[serde(default)]
    pub(crate) axis: Axis,
    #[serde(default)]
    space: Space,
}
impl Gradient {
    pub(crate) fn translucent_fill(&self) -> bool {
        self.fill.as_ref().is_some_and(|stops| stops.iter().any(|(_, rgba)| rgba[3] != 255))
    }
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
        for &(pos, rgba) in stops.into_iter().flatten() {
            buf.extend(pos.to_le_bytes());
            buf.extend(rgba);
        }
        stops.is_some()
    }
}
pub(crate) fn packed_stops(stops: &[Stop]) -> impl Iterator<Item = f32> + '_ {
    let with_alpha = stops.iter().any(|(_, rgba)| rgba[3] < 255);
    let count = stops.len() as f32 * if with_alpha { -1. } else { 1. };
    std::iter::once(count).chain(stops.iter().flat_map(move |&(pos, rgba)| {
        let values = rgba.map(|v| f32::from(v) / 255.);
        std::iter::once(pos as f32).chain(values.into_iter().take(3 + usize::from(with_alpha)))
    }))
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
    let mut stops = Vec::with_capacity(count as usize);
    let mut previous = f64::NEG_INFINITY;
    for _ in 0..count {
        let pos = data.time()?;
        if pos <= previous {
            return Err("gradient needs strictly ordered stops");
        }
        previous = pos;
        stops.push((pos, data.take(4)?.try_into().unwrap()));
    }
    let words = packed_stops(&stops).map(f32::to_bits).collect::<Vec<_>>();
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
/// Paint and opacity for both sides of a feathered wipe, plus its optional tint.
pub(super) fn wipe_paint(
    table: &mut Table,
    r: &mut Reader,
    local: u8,
) -> Result<i32, &'static str> {
    use crate::records::color_words;
    let [red, green, blue, alpha] = color_words(r.u32()?);
    let width = r.time()?;
    let waiting_opacity = f32::from_bits(r.u32()?);
    let sung_opacity = r.u32()?;
    let core = if r.u32()? == 0 {
        -1
    } else {
        table.add(&color_words(r.u32()?), &[], false)? as i32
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
        (f32::from_bits(alpha) * waiting_opacity).to_bits(),
        sung_opacity,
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
        0,
        0,
    ];
    Ok(table.add(&words, &tags, false)? as i32)
}

