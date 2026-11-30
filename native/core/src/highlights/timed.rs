//! Build the rectangle track for one region of a named, seekable highlight.
use super::{Mode, Paint, Projection, Query, Region};
use crate::timeline::{samples::grid, seconds, Rate};
use serde::Deserialize;
use serde_json::Value;

#[derive(Deserialize)]
struct Pass {
    time: [f64; 2],
    region: Region,
    #[serde(default)]
    round: usize,
    #[serde(default)]
    rate: Rate,
    #[serde(default)]
    reverse: bool,
}
impl Pass {
    fn region(&self, time: f64) -> Region {
        let [start, end] = self.time;
        let [lo, hi] = self.region;
        let (a, b) = if self.reverse { (hi, lo) } else { (lo, hi) };
        let edge = if time >= end {
            b
        } else if time <= start {
            a
        } else {
            a + (b - a) * self.rate.at((time - start) / (end - start)).clamp(0., 1.)
        };
        if self.reverse {
            [edge, hi]
        } else {
            [lo, edge]
        }
    }
}
#[derive(Deserialize)]
struct Layer {
    #[serde(default)]
    priority: i64,
    #[serde(default)]
    appearance: Value,
    #[serde(default)]
    reset: bool,
    #[serde(default)]
    hide: bool,
    passes: Vec<Pass>,
}
impl Layer {
    fn regions(&self, time: f64) -> Vec<Region> {
        let started = &self.passes[..self.passes.partition_point(|p| p.time[0] <= time)];
        let Some(last) = started.last() else {
            return Vec::new();
        };
        if self.hide && time >= self.passes.last().unwrap().time[1] {
            return Vec::new();
        }
        let mut ranges: Vec<_> = started
            .iter()
            .filter(|p| !self.reset || p.round == last.round)
            .map(|p| p.region(time))
            .filter(|r| r[0] < r[1])
            .collect();
        ranges.sort_unstable_by(|a, b| a[0].total_cmp(&b[0]));
        let mut merged = Vec::<Region>::new();
        for [lo, hi] in ranges {
            match merged.last_mut() {
                Some(last) if lo <= last[1] => last[1] = last[1].max(hi),
                _ => merged.push([lo, hi]),
            }
        }
        merged
    }
}
#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct Strip {
    mode: Mode,
    project: Projection,
    layers: Vec<Layer>,
    window: [f64; 2],
    fps: f64,
    #[serde(default)]
    clock_start: f64,
    #[serde(default)]
    source_origin: f64,
    #[serde(default)]
    delay: f64,
    #[serde(default)]
    index: usize,
    #[serde(default)]
    vertical: bool,
}
impl Strip {
    pub(crate) fn keys(self) -> Result<Vec<(f64, [f64; 4])>, &'static str> {
        for layer in &self.layers {
            if layer.passes.is_empty()
                || layer
                    .passes
                    .iter()
                    .any(|p| p.time[0] < 0. || p.time[1] < p.time[0] || p.region[1] < p.region[0])
                || layer
                    .passes
                    .windows(2)
                    .any(|w| w[0].time[1] > w[1].time[0] || w[0].round > w[1].round)
            {
                return Err("highlight passes must be ordered and nonoverlapping");
            }
        }
        let [start, stop] = self.window;
        if start >= stop {
            return Err("highlight clip needs a positive sample window");
        }
        let times = grid(start, stop, self.fps, &[])
            .ok_or("invalid highlight sample clock or too many samples")?;
        let mut query = Query {
            mode: self.mode,
            project: Some(self.project),
            compare_host_paints: false,
            layers: self
                .layers
                .iter()
                .map(|h| Paint {
                    priority: h.priority,
                    appearance: h.appearance.clone(),
                    regions: Vec::new(),
                })
                .collect(),
        };
        let mut keys = Vec::with_capacity(times.len() - 1);
        for t in times.into_iter().take_while(|&t| t < stop) {
            let local = seconds(t - self.clock_start);
            let source = self.source_origin + local - self.delay;
            for (paint, h) in query.layers.iter_mut().zip(&self.layers) {
                paint.regions = h.regions(source);
            }
            let rect = match query.evaluate()?.local.get(self.index) {
                Some(&[l, r]) if self.vertical => [-65536., l, 65536., r],
                Some(&[l, r]) => [l, -65536., r, 65536.],
                None => [0.; 4],
            };
            keys.push((local, rect));
        }
        Ok(keys)
    }
}
