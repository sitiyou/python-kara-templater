//! Seekable linear sweep fronts with held ends and instantaneous jumps.
use crate::timeline::seconds;
use serde::Deserialize;
use serde_json::{json, Value};
use std::slice;

pub(crate) type Key = [f64; 2];

pub(crate) fn prepare(keys: &mut [Key]) -> Result<(), &'static str> {
    if keys.is_empty() {
        return Err("a sweep front needs at least one key");
    }
    for key in &mut *keys {
        if !key.iter().all(|v| v.is_finite()) {
            return Err("front keys must be finite");
        }
        key[0] = seconds(key[0]);
    }
    if keys.windows(2).any(|w| w[1][0] < w[0][0]) {
        return Err("front times must be nondecreasing");
    }
    if keys.windows(3).any(|w| w[2][0] == w[0][0]) {
        return Err("a front jump has at most two keys at one time");
    }
    Ok(())
}
fn at(keys: &[Key], time: f64) -> f64 {
    let t = seconds(time);
    let i = keys.partition_point(|&[s, _]| s <= t);
    if i == 0 {
        return keys[0][1];
    }
    let [a, x] = keys[i - 1];
    match keys.get(i) {
        None => x,
        Some(&[b, y]) => x + (y - x) * ((t - a) / (b - a)),
    }
}
fn crossings(keys: &[Key], position: f64) -> impl Iterator<Item = Key> + '_ {
    keys.windows(2).filter_map(move |pair| {
        let ([t, x], [end, y]) = (pair[0], pair[1]);
        (x < position && position <= y || y <= position && position < x).then_some({
            [
                if position == y {
                    end
                } else {
                    t + (end - t) * ((position - x) / (y - x))
                },
                if x < y { 1. } else { -1. },
            ]
        })
    })
}
pub(crate) fn window(keys: &[Key], end: f64) -> Vec<Key> {
    let end = seconds(end);
    let mut out = Vec::new();
    if !keys.iter().any(|k| k[0] == 0.) {
        out.push([0., at(keys, 0.)]);
    }
    out.extend(keys.iter().copied().filter(|&[t, _]| t >= 0. && t <= end));
    if out.last().unwrap()[0] < end {
        out.push([end, at(keys, end)]);
    }
    out
}

#[derive(Deserialize)]
pub(crate) struct Query {
    keys: Vec<Key>,
    time: Option<f64>,
    position: Option<f64>,
    end: Option<f64>,
}
impl Query {
    pub fn evaluate(mut self) -> Result<Value, &'static str> {
        prepare(&mut self.keys)?;
        if let Some(end) = self.end {
            if end < 0. {
                return Err("front window must be nonnegative");
            }
            self.keys = window(&self.keys, end);
        }
        Ok(json!({"at":self.time.map(|t| at(&self.keys,t)),
            "crossings":self.position.map(|p| crossings(&self.keys,p).collect::<Vec<_>>()), "keys":self.keys}))
    }
}

/// # Safety
/// keys spans n aligned time/position pairs, validated and canonicalized on success.
#[no_mangle]
pub unsafe extern "C" fn kara_front_prepare(keys: *mut Key, n: usize) -> i32 {
    if n == 0 {
        return 1;
    }
    match prepare(slice::from_raw_parts_mut(keys, n)) {
        Ok(()) => 0,
        Err("front times must be nondecreasing") => 2,
        Err("a front jump has at most two keys at one time") => 3,
        Err(_) => 4,
    }
}
/// # Safety
/// keys spans n nonempty, prepared time/position pairs.
#[no_mangle]
pub unsafe extern "C" fn kara_front_at(keys: *const Key, n: usize, time: f64) -> f64 {
    if n == 0 {
        return f64::NAN;
    }
    at(slice::from_raw_parts(keys, n), time)
}
/// # Safety
/// keys spans n prepared pairs and out has space for n output pairs.
#[no_mangle]
pub unsafe extern "C" fn kara_front_crossings(
    keys: *const Key,
    n: usize,
    position: f64,
    out: *mut Key,
) -> usize {
    let mut count = 0;
    for hit in crossings(slice::from_raw_parts(keys, n), position) {
        out.add(count).write(hit);
        count += 1;
    }
    count
}

/// Project the source edge onto each cell's visible drawing interval. The
/// nearest measured cell owns the point, with ties resolved in source order.
/// # Safety
/// ptr spans count little-endian records of eight doubles: cell box (x, y,
/// width, height), source interval and drawing interval. out holds two doubles.
#[no_mangle]
pub unsafe extern "C" fn kara_project_front(
    ptr: *const u8,
    count: usize,
    edge: f64,
    vertical: u32,
    out: &mut [f64; 2],
) -> i32 {
    let cells = crate::packed::records::<8>(slice::from_raw_parts(ptr, count * 64));
    if !edge.is_finite() {
        return -1;
    }
    let mut nearest = f64::INFINITY;
    *out = [0.; 2];
    for &[x, y, w, h, a, b, lo, hi] in cells.iter() {
        if !(b > a && hi >= lo && w >= 0. && h >= 0.)
            || ![x, y, w, h, a, b, lo, hi].iter().all(|v| v.is_finite())
        {
            return -1;
        }
        let axis = lo + (edge - a) * (hi - lo) / (b - a);
        let (start, extent) = if vertical != 0 { (y, h) } else { (x, w) };
        let distance = (start - axis).max(axis - (start + extent)).max(0.);
        if distance < nearest {
            *out = if vertical != 0 {
                [x + w / 2., axis]
            } else {
                [axis, y + h / 2.]
            };
            nearest = distance;
        }
    }
    if out.iter().all(|v| v.is_finite()) {
        0
    } else {
        -1
    }
}
