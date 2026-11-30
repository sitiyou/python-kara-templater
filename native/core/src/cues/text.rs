//! Center each measured countdown label in a shared reserved box.
use super::{Point, Result};
use serde::{Deserialize, Serialize};

#[derive(Deserialize)]
pub(super) struct Input {
    pub metrics: Vec<Point>,
    pub steps: Vec<f64>,
}
#[derive(Serialize)]
pub(super) struct Plan {
    pub size: Point,
    // Local x, absolute birth and release.
    pub labels: Vec<[f64; 3]>,
}
impl Input {
    pub fn plan(&self) -> Result<Plan> {
        if self.metrics.is_empty() || self.metrics.len() + 1 != self.steps.len() {
            return Err("countdown labels must match the explicit step intervals");
        }
        if self.metrics.iter().flatten().any(|v| *v < 0.)
            || self.steps.windows(2).any(|w| w[0] < 0. || w[0] >= w[1])
        {
            return Err("invalid countdown metrics or step intervals");
        }
        let size = self
            .metrics
            .iter()
            .fold([0_f64; 2], |[w, h], m| [w.max(m[0]), h.max(m[1])]);
        let labels = self
            .metrics
            .iter()
            .zip(self.steps.windows(2))
            .map(|(m, t)| [(size[0] - m[0]) / 2., t[0], t[1]])
            .collect();
        Ok(Plan { size, labels })
    }
}

fn defaults() -> Vec<String> {
    ["3", "2", "1"].map(str::to_owned).into()
}
#[derive(Clone, Deserialize)]
#[serde(rename_all = "camelCase")]
pub(super) struct Text {
    #[serde(default = "defaults")]
    pub labels: Vec<String>,
    pub font_size: Option<f64>,
    pub fonts: Option<Vec<usize>>,
}
