//! Resolve overlapping paint contributions and project their strips into glyph coordinates.
pub(crate) mod paint;
mod replacement;
mod row;
pub(crate) mod timed;
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::{collections::BTreeSet, slice};

type Region = [f64; 2];
#[derive(Deserialize)]
#[serde(rename_all = "lowercase")]
enum Mode {
    Union,
    Priority,
    Layer,
}
#[derive(Deserialize)]
struct Paint {
    #[serde(default)]
    priority: i64,
    #[serde(default)]
    appearance: Value,
    regions: Vec<Region>,
}
#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Projection {
    body: Region,
    drawing: Region,
    glyph_left: f64,
    scale: f64,
    owner: Option<usize>,
    #[serde(default)]
    complement: bool,
}
#[derive(Deserialize)]
struct Query {
    mode: Mode,
    layers: Vec<Paint>,
    project: Option<Projection>,
    #[serde(default)]
    compare_host_paints: bool,
}
#[derive(Default, Serialize)]
struct Coverage {
    strips: Vec<(Region, Vec<usize>)>,
    local: Vec<Region>,
    comparisons: BTreeSet<[usize; 2]>,
}
impl Projection {
    fn map(&self, [left, right]: Region) -> Result<Option<Region>, &'static str> {
        let [a, b] = self.body;
        let [lo, hi] = [a.max(left), b.min(right)];
        if lo >= hi {
            return Ok(None);
        }
        let factor = (self.drawing[1] - self.drawing[0]) / (b - a);
        let x = |v| (self.drawing[0] + (v - a) * factor - self.glyph_left) / self.scale;
        let l = if lo == a { -65536. } else { x(lo) };
        let r = if hi == b { 65536. } else { x(hi) };
        if !l.is_finite() || !r.is_finite() || r < l {
            return Err("invalid projected highlight region");
        }
        Ok((l < r).then_some([l, r]))
    }
}
impl Query {
    fn evaluate(&self) -> Result<Coverage, &'static str> {
        if let Some(p) = &self.project {
            if p.body[0] >= p.body[1]
                || p.drawing[1] < p.drawing[0]
                || p.scale <= 0.
                || p.owner.is_some_and(|i| i >= self.layers.len())
            {
                return Err("invalid highlight projection");
            }
        }
        let mut events = Vec::new();
        for (i, paint) in self.layers.iter().enumerate() {
            for &[left, right] in &paint.regions {
                if right < left {
                    return Err("region is reversed");
                }
                if left < right {
                    events.extend([(left, i, true), (right, i, false)]);
                }
            }
        }
        events.sort_unstable_by(|a, b| a.0.total_cmp(&b.0));
        let mut active = BTreeSet::new();
        let mut counts = vec![0usize; self.layers.len()];
        let mut coverage = Coverage::default();
        let mut i = 0;
        while i < events.len() {
            let left = events[i].0;
            while i < events.len() && events[i].0 == left {
                let (_, index, opens) = events[i];
                if opens {
                    counts[index] += 1;
                } else {
                    counts[index] -= 1;
                }
                if counts[index] == 0 {
                    active.remove(&index);
                } else {
                    active.insert(index);
                }
                i += 1;
            }
            let Some(&(right, _, _)) = events.get(i) else {
                break;
            };
            if active.is_empty() {
                continue;
            }
            let mut owners: Vec<_> = active.iter().copied().collect();
            match self.mode {
                Mode::Layer => {
                    owners.sort_by_key(|&j| self.layers[j].priority);
                    if owners
                        .windows(2)
                        .any(|pair| self.layers[pair[0]].priority == self.layers[pair[1]].priority)
                    {
                        return Err("layered highlights require distinct priorities at overlaps");
                    }
                }
                Mode::Priority | Mode::Union => {
                    if matches!(self.mode, Mode::Priority) {
                        let top = owners
                            .iter()
                            .map(|&j| self.layers[j].priority)
                            .max()
                            .unwrap();
                        owners.retain(|&j| self.layers[j].priority == top);
                    }
                    let first = &self.layers[owners[0]].appearance;
                    if owners
                        .iter()
                        .skip(1)
                        .any(|&j| &self.layers[j].appearance != first)
                    {
                        return Err(match self.mode {
                            Mode::Union => {
                                "union highlights require identical appearance at overlaps"
                            }
                            _ => "conflicting equal-priority highlights",
                        });
                    }
                    if self.compare_host_paints {
                        coverage
                            .comparisons
                            .extend(owners[1..].iter().map(|&j| [owners[0], j]));
                    }
                    owners.truncate(1);
                }
            }
            if let Some(p) = &self.project {
                if p.owner.is_none_or(|j| owners.contains(&j)) {
                    if let Some([lo, hi]) = p.map([left, right])? {
                        match coverage.local.last_mut() {
                            Some(last) if lo <= last[1] => last[1] = last[1].max(hi),
                            _ => coverage.local.push([lo, hi]),
                        }
                    }
                }
            } else {
                coverage.strips.push(([left, right], owners));
            }
        }
        if self.project.as_ref().is_some_and(|p| p.complement) {
            let mut prev = -65536.;
            for [lo, hi] in std::mem::take(&mut coverage.local) {
                if prev < lo {
                    coverage.local.push([prev, lo]);
                }
                prev = hi;
            }
            if prev < 65536. {
                coverage.local.push([prev, 65536.]);
            }
        }
        Ok(coverage)
    }
}
/// # Safety
/// Input spans len bytes of JSON. Free the returned status and payload with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_highlight_regions(
    ptr: *const u8,
    len: usize,
    size: *mut usize,
) -> *mut u8 {
    let result = serde_json::from_slice::<Query>(slice::from_raw_parts(ptr, len))
        .map_err(|e| e.to_string())
        .and_then(|q| q.evaluate().map_err(String::from));
    crate::ass::response(result, &mut *size)
}
