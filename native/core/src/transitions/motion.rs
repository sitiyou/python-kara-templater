//! Compile measured lyric target geometry into a catalog motion on both authoring hosts.
use crate::timeline::Rate;
use serde::{Deserialize, Serialize};

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub(super) struct Target<'a> {
    pub kind: &'a str,
    pub entering: bool,
    #[serde(default)]
    pub hide: bool,
    pub center: [f64; 2],
    pub baseline: [f64; 2],
    pub centered: bool,
    pub right: f64,
    pub shared_center: Option<f64>,
    pub body_delta: Option<f64>,
    pub em: f64,
    pub ordinal: usize,
    pub count: usize,
    pub height: f64,
    pub seed: u32,
    #[serde(default)]
    pub row: usize,
}
#[derive(Serialize)]
pub(super) struct Motion {
    pub effect: &'static str,
    pub parameters: Vec<f64>,
    pub rate: Rate,
}
impl Target<'_> {
    pub fn motion(&self) -> Motion {
        let kind = self.kind;
        let enter = f64::from(self.entering);
        let [x, y] = self.center;
        let mid = self.shared_center.unwrap_or(x);
        let spread = if self.count < 2 {
            0.
        } else {
            2. * self.ordinal as f64 / (self.count - 1) as f64 - 1.
        };
        let [px, py] = if self.centered {
            self.center
        } else {
            self.baseline
        };
        let (effect, parameters) = if self.hide {
            ("hide", vec![])
        } else {
            match kind {
                "fade" | "char_fade" => (if self.entering { "FadeIn" } else { "FadeOut" }, vec![]),
                "slide_in" | "slide_out" | "rise" | "wave_in" | "tracking_in" => {
                    let n = match kind {
                        "rise" => 1,
                        "wave_in" => 2,
                        "tracking_in" => 3,
                        _ => 0,
                    };
                    let [dx, dy] =
                        super::slide::offset(n, self.em, spread, self.entering, self.row);
                    ("Slide", vec![dx, dy, enter, f64::from(n >= 2)])
                }
                "four_way_in" => {
                    let [dx, dy] = match self.ordinal % 4 {
                        0 => [-0.6 * self.em, 0.],
                        1 => [0., -0.85 * self.em],
                        2 => [0., 0.85 * self.em],
                        _ => [0.6 * self.em, 0.],
                    };
                    ("Slide", vec![dx, dy, enter, 0.])
                }
                "char_drip" => ("char_drip", vec![self.right, 0., enter]),
                "tilt_pop" if self.entering => ("tilt_pop", vec![x, y, px, py]),
                "utopia" if self.entering => ("utopia_in", vec![px, py, enter]),
                "utopia" | "tilt_pop" => (
                    "utopia_out",
                    vec![
                        px,
                        py,
                        0.,
                        self.height / 15.,
                        f64::from(self.centered),
                        x,
                        y,
                    ],
                ),
                "converge_out" => (
                    "converge_out",
                    vec![
                        mid,
                        y,
                        enter,
                        self.body_delta
                            .unwrap_or(-spread * self.em * self.count as f64 / 2.),
                    ],
                ),
                "scatter_out" => {
                    let [dx, dy, spin] = super::scatter::travel(
                        self.seed.wrapping_add(self.ordinal as u32),
                        self.em,
                    );
                    ("scatter_out", vec![mid, y, enter, dx, dy, spin])
                }
                _ => (
                    match kind {
                        "spin_flip" => "spin_flip",
                        "glow_in" | "glow_out" => "glow",
                        "stretch_in" | "stretch_out" => "stretch",
                        "assemble_in" => "assemble_in",
                        "dissolve_out" => "dissolve_out",
                        _ => "transition_fade",
                    },
                    vec![mid, y, enter],
                ),
            }
        };
        let rate = match kind {
            "fade" | "slide_in" | "slide_out" | "rise" if !self.hide => Rate::EaseOut,
            "wave_in" | "tracking_in" | "four_way_in" if !self.hide => Rate::Smooth,
            _ => Rate::Linear,
        };
        Motion {
            effect,
            parameters,
            rate,
        }
    }
}
