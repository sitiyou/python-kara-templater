//! Interleave binary local poses and schedules with named (e.g. world) layers.
use super::{authored::Timeline, Definition, Result};
use crate::hook_index::Reader;
use serde_json::{json, Value};
use std::collections::HashMap;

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

/// Expand the binary authoring table into independently editable named layers.
/// Repeated base poses refer to their first occurrence, preserving all public indices.
fn describe(input: &[u8]) -> Result<Vec<Value>> {
    let mut data = Reader(input);
    let len = data.u32()? as usize;
    let named =
        serde_json::from_slice(data.take(len)?).map_err(|_| "invalid named motion layers")?;
    let mut bases = HashMap::new();
    interleave(named, data.0, |i, record| {
        let key = (record.pose.map(f64::to_bits), record.fill, record.outline);
        let source = *bases.entry(key).or_insert(i);
        let mut layer = if source == i {
            let [x, y, sx, sy, kx, ky, rotation, opacity, border] = record.pose;
            let mut base = json!({});
            for (name, v, default) in [
                ("position", [x, y], [0., 0.]),
                ("scale", [sx, sy], [1., 1.]),
                ("skew", [kx, ky], [0., 0.]),
            ] {
                if v != default {
                    base[name] = json!(v);
                }
            }
            for (name, v, default) in [
                ("rotation", rotation, 0.),
                ("opacity", opacity, 1.),
                ("border", border, 0.),
            ] {
                if v != default {
                    base[name] = json!(v);
                }
            }
            for (name, rgb, default) in [
                ("fill", record.fill, 0xffffff),
                ("outline", record.outline, 0),
            ] {
                if rgb != default {
                    base[name] = json!([16, 8, 0].map(|s: u32| f64::from((rgb >> s) & 255) / 255.));
                }
            }
            json!({"base":base})
        } else {
            json!({"baseFrom":source})
        };
        if let Some(source) = record.calls_from {
            layer["callsFrom"] = json!(source);
        }
        if let Some(timeline) = record.timeline {
            layer["timeline"] = json!(timeline);
        }
        layer
    })
}

/// # Safety
/// Input contains a length-prefixed JSON array followed by motion layer records.
/// Release the returned status-prefixed JSON using kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_describe_motion_layers(
    ptr: *const u8,
    len: usize,
    out: &mut usize,
) -> *mut u8 {
    crate::ass::response(
        describe(std::slice::from_raw_parts(ptr, len)).map_err(String::from),
        out,
    )
}
