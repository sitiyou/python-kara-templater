//! Layout of bar countdowns and flashing volume columns in local script coordinates.
use super::{Point, Result};
use serde::{Deserialize, Serialize};

fn two() -> f64 {
    2.
}
fn three() -> f64 {
    3.
}
fn one() -> f64 {
    1.
}
fn three_flashes() -> usize {
    3
}
fn four_columns() -> usize {
    4
}
fn transition() -> f64 {
    0.67
}
fn half() -> f64 {
    0.5
}
fn quarter() -> f64 {
    0.25
}

#[derive(Clone, Deserialize)]
#[serde(rename_all = "camelCase")]
pub(super) struct Bars {
    #[serde(default)]
    pub(super) steps: Vec<f64>,
    pub(super) host_size: Option<f64>,
    width: Option<f64>,
    height: Option<f64>,
    #[serde(default = "two")]
    pub(super) border: f64,
    #[serde(default)]
    right_to_left: bool,
}
#[derive(Serialize)]
pub(super) struct BarPlan {
    pub(super) size: Point,
    pub(super) border: f64,
    pub(super) bars: Vec<[f64; 5]>,
}
impl Bars {
    pub(super) fn plan(&self) -> Result<BarPlan> {
        let height = self.height.or(self.host_size).unwrap_or(48.);
        let width = self.width.unwrap_or(height * 1.5);
        if width <= 0. || height <= 0. || self.border < 0. {
            return Err("rectangle dimensions must be positive and border nonnegative");
        }
        if self.steps.len() < 2 || self.steps.windows(2).any(|w| w[1] <= w[0]) {
            return Err("invalid countdown step times");
        }
        let count = self.steps.len() - 1;
        let border = self.border.min(width / 4.).min(height / 4.);
        let inner = width - 2. * border;
        let bar = if count == 1 {
            inner
        } else {
            inner / count as f64 * 0.45
        };
        let pitch = (inner - bar) / count.saturating_sub(1).max(1) as f64;
        let bars = (0..count)
            .map(|i| {
                let h = (height - 2. * border) * (1. - 0.5 * i as f64 / count as f64);
                [
                    border + i as f64 * pitch,
                    (height - h) / 2.,
                    bar,
                    h,
                    self.steps[if self.right_to_left { count - i } else { i + 1 }],
                ]
            })
            .collect();
        Ok(BarPlan {
            size: [width, height],
            border,
            bars,
        })
    }
}

#[derive(Clone, Default, Deserialize)]
#[serde(rename_all = "lowercase")]
enum Align {
    Top,
    #[default]
    Center,
    Bottom,
}
#[derive(Clone, Deserialize)]
#[serde(rename_all = "camelCase")]
pub(super) struct Volume {
    #[serde(default)]
    pub(super) lifetime: Point,
    pub(super) host_size: Option<f64>,
    pub(super) host_border: Option<f64>,
    height: Option<f64>,
    pub(super) border: Option<f64>,
    countdown: Option<f64>,
    #[serde(default = "half")]
    size_ratio: f64,
    #[serde(default = "quarter")]
    column_width_ratio: f64,
    #[serde(default = "three")]
    ratio: f64,
    #[serde(default)]
    spacing: f64,
    #[serde(default)]
    align: Align,
    #[serde(default = "four_columns")]
    count: usize,
    #[serde(default = "three_flashes")]
    pub(super) flashes: usize,
    #[serde(default = "one")]
    pub(super) flash_ratio: f64,
    #[serde(default = "transition")]
    transition: f64,
}
#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub(super) struct VolumePlan {
    pub(super) size: Point,
    pub(super) edge: f64,
    pub(super) right: f64,
    pub(super) note: f64,
    // local start and duration, target opacity, and whether to hold the result
    pub(super) flashes: Vec<(f64, f64, f64, bool)>,
    // local left, top, width and height followed by the absolute fill time
    pub(super) columns: Vec<[f64; 5]>,
}
impl Volume {
    pub(super) fn plan(&self) -> Result<VolumePlan> {
        let [first, end] = self.lifetime;
        let duration = end - first;
        let host = self.host_size.unwrap_or(100.);
        if first < 0.
            || duration <= 0.
            || host <= 0.
            || self.count == 0
            || self.ratio <= 0.
            || self.size_ratio <= 0.
            || self.column_width_ratio <= 0.
            || self.spacing < 0.
            || self.flash_ratio < 0.
            || !(0. ..=1.).contains(&self.transition)
            || self.height.is_some_and(|v| v <= 0.)
            || self.border.is_some_and(|v| v < 0.)
            || self.countdown.is_some_and(|v| v <= 0.)
        {
            return Err("invalid volume cue timing or dimensions");
        }
        let active = duration.min(self.countdown.unwrap_or(duration));
        let fill = active / (self.flashes as f64 * self.flash_ratio + 1.);
        let cycle = fill * self.flash_ratio;
        let mut flashes = Vec::new();
        if cycle > 0. {
            flashes
                .try_reserve(self.flashes.checked_mul(2).ok_or("too many cue flashes")?)
                .map_err(|_| "too many cue flashes")?;
            for i in 0..self.flashes {
                let start = duration - active + cycle * i as f64;
                if self.transition == 0. {
                    flashes.push((start + cycle / 4., cycle / 2., 0., false));
                } else {
                    let fade = cycle * self.transition / (6. * 0.67);
                    flashes.push((start + cycle / 6., fade, 0., true));
                    flashes.push((start + cycle * 5. / 6. - fade, fade, 1., true));
                }
            }
        }
        let size = self
            .height
            .unwrap_or_else(|| (host * self.size_ratio + 0.5).floor().max(4.));
        let width = (size * self.column_width_ratio + 0.5).floor().max(1.);
        let cap = (width / 2.).floor();
        let border = self.border.unwrap_or_else(|| {
            self.host_border
                .map_or(8., |p| (2. * p * (size / host) + 0.5).floor())
                .min(cap)
                / 2.
        });
        let edge = 2. * border;
        let pitch = width + 2. * edge + self.spacing;
        let right = edge + (self.count - 1) as f64 * pitch + width;
        let top = self.ratio.min(1.) * size;
        let bottom = top / self.ratio;
        let align = match self.align {
            Align::Top => 0.,
            Align::Center => 0.5,
            Align::Bottom => 1.,
        };
        let mut columns = Vec::new();
        columns
            .try_reserve(self.count)
            .map_err(|_| "too many cue columns")?;
        for i in 0..self.count {
            let height =
                top + (bottom - top) * i as f64 / self.count.saturating_sub(1).max(1) as f64;
            let change = (end - fill * (1. - i as f64 / self.count as f64)).max(first);
            columns.push([
                edge + i as f64 * pitch,
                (size - height) * align,
                width,
                height.max(1.),
                change,
            ]);
        }
        Ok(VolumePlan {
            size: [self.count as f64 * pitch - self.spacing, size],
            edge,
            right,
            note: fill / self.count as f64,
            flashes,
            columns,
        })
    }
}
