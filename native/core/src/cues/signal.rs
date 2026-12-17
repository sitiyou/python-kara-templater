//! Size and extinguish each lamp on its own absolute countdown interval.
use super::{Point, Result};
use serde::{Deserialize, Serialize};

#[derive(Clone, Default, Deserialize)]
#[serde(rename_all = "snake_case")]
enum Direction {
    #[default]
    LeftToRight,
    RightToLeft,
}

fn transition() -> f64 {
    0.67
}
fn brightness() -> f64 {
    0.6
}
#[derive(Clone, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub(super) struct Signal {
    #[serde(skip)]
    pub steps: Vec<f64>,
    size: Option<f64>,
    #[serde(default = "super::default_size_ratio")]
    size_ratio: f64,
    pub host_size: Option<f64>,
    pub role_size: Option<f64>,
    pub host_border: Option<f64>,
    border: Option<f64>,
    pub shape: Option<String>,
    pub path: Option<String>,
    #[serde(default)]
    direction: Direction,
    #[serde(default)]
    spacing: f64,
    #[serde(default = "transition")]
    transition: f64,
    #[serde(default = "brightness")]
    pub edge_brightness: f64,
    #[serde(default)]
    pub slide: Point,
}

#[derive(Serialize)]
pub(super) struct Plan {
    pub size: Point,
    pub border: f64,
    pub shine: Option<[f64; 3]>,
    // Slot x, absolute step start and end, fade duration.
    pub lamps: Vec<[f64; 4]>,
}
impl Signal {
    pub fn plan(&self) -> Result<Plan> {
        let host = self.host_size.unwrap_or(crate::DEFAULT_LYRIC_SIZE);
        let role = self.role_size.unwrap_or(host);
        if self.steps.len() < 2
            || self.steps.windows(2).any(|w| w[1] <= w[0])
            || self.steps[0] < 0.
            || host <= 0.
            || role <= 0.
            || self.size_ratio <= 0.
            || self.size.is_some_and(|v| v <= 0.)
            || self.border.is_some_and(|v| v < 0.)
            || self.host_border.is_some_and(|v| v < 0.)
            || self.spacing < 0.
            || !(0. ..=1.).contains(&self.transition)
            || !(0. ..=1.).contains(&self.edge_brightness)
        {
            return Err("invalid signal cue timing or dimensions");
        }
        let size = self
            .size
            .unwrap_or_else(|| (host * self.size_ratio + 0.5).floor().max(4.));
        let border = self.border.unwrap_or_else(|| {
            self.host_border
                .map_or(8., |b| (2. * b * (size / role) + 0.5).floor())
                .min((size / 2.).floor())
                / 2.
        });
        let shine = match self.shape.as_deref().unwrap_or("circle") {
            "petal" => Some([0.41, 0.35, 0.09]),
            "sparkle" => Some([0.47, 0.45, 0.065]),
            "diamond" => Some([0.43, 0.37, 0.10]),
            "heart" => Some([0.26, 0.29, 0.11]),
            "crescent" => Some([0.28, 0.38, 0.09]),
            "leaf" => Some([0.39, 0.38, 0.08]),
            "bolt" => Some([0.53, 0.25, 0.075]),
            "star" => Some([0.5, 0.36, 0.10]),
            "note8" | "note16" => Some([0.29, 0.745, 0.06]),
            "notepair" => Some([0.20, 0.705, 0.055]),
            "circle" => Some([0.34, 0.34, 0.16]),
            "custom" => None,
            _ => return Err("unknown lamp shape"),
        }
        .filter(|_| self.edge_brightness > 0.)
        .map(|v| v.map(|x| x * size));
        let count = self.steps.len() - 1;
        let pitch = size * 1.5 + self.spacing;
        let lamps = self
            .steps
            .windows(2)
            .enumerate()
            .map(|(i, w)| {
                let slot = match self.direction {
                    Direction::LeftToRight => i,
                    Direction::RightToLeft => count - 1 - i,
                };
                let [start, stop] = [w[0], w[1]];
                [
                    slot as f64 * pitch,
                    start,
                    stop,
                    (stop - start) * self.transition,
                ]
            })
            .collect();
        Ok(Plan {
            size: [size + (count - 1) as f64 * pitch, size],
            border,
            shine,
            lamps,
        })
    }
}
