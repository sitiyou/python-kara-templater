//! Interleave binary local poses and schedules with named (e.g. world) layers.
use super::{authored::Timeline, Definition, Result};
use crate::hook_index::Reader;

struct Record {
    pose: [f64; 9],
    fill: u32,
    outline: u32,
    calls_from: Option<usize>,
    timeline: Option<Timeline>,
}

pub(in crate::portable_scene) fn unpack(
    named: Vec<Definition>,
    bytes: &[u8],
) -> Result<Vec<Definition>> {
    interleave(named, bytes, |_, r| Definition {
        base: None,
        base_values: Some((r.pose, r.fill, r.outline)),
        base_from: None,
        calls: None,
        calls_from: r.calls_from,
        timeline: r.timeline,
        world: None,
    })
}

fn interleave<T>(
    named: Vec<T>,
    bytes: &[u8],
    mut convert: impl FnMut(usize, Record) -> T,
) -> Result<Vec<T>> {
    let mut input = Reader(bytes);
    let total_named = named.len();
    let mut named = named.into_iter();
    let mut output = Vec::with_capacity(total_named + bytes.len() / 88);
    let mut consumed = 0;
    while !input.0.is_empty() {
        let before = input.u32()? as usize;
        if !(consumed..=total_named).contains(&before) {
            return Err("invalid packed motion layer position");
        }
        output.extend(named.by_ref().take(before - consumed));
        consumed = before;
        let schedule = input.u32()?;
        let mut pose = [0.; 9];
        for value in &mut pose {
            *value = input.time()?;
        }
        let fill = input.u32()?;
        let outline = input.u32()?;
        if fill > 0xffffff || outline > 0xffffff {
            return Err("motion layer colors must be 24-bit RGB");
        }
        let (calls_from, timeline) = match schedule {
            u32::MAX => (None, None),
            0xfffffffe => (None, Some(Timeline::read(&mut input)?)),
            index => (Some(index as usize), None),
        };
        if calls_from.is_some_and(|i| i >= output.len()) {
            return Err("callsFrom must refer to an earlier motion layer");
        }
        output.push(convert(
            output.len(),
            Record {
                pose,
                fill,
                outline,
                calls_from,
                timeline,
            },
        ));
    }
    output.extend(named);
    Ok(output)
}

