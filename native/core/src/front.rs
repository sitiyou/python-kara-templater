//! Seekable linear sweep fronts with held ends and instantaneous jumps.
use crate::timeline::seconds;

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



