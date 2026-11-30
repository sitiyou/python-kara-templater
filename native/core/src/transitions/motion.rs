//! Compile measured lyric target geometry into a catalog motion on both authoring hosts.
use crate::timeline::Rate;
use serde::{Deserialize, Serialize};
use std::slice;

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
            "wave_in" | "tracking_in" if !self.hide => Rate::Smooth,
            _ => Rate::Linear,
        };
        Motion {
            effect,
            parameters,
            rate,
        }
    }
}
// Center and baseline pivot in glyph coordinates, selected font em, right cell edge,
// displacement to the body center, and optional shared reading edges.
#[derive(Deserialize)]
struct Cell(
    [f64; 2],
    [f64; 2],
    Option<f64>,
    f64,
    Option<f64>,
    Option<[f64; 2]>,
);

#[derive(Deserialize)]
pub(super) struct Line {
    root: Cell,
    cells: Vec<Cell>,
    height: f64,
    seed: u32,
    zoom: bool,
    #[serde(default)]
    row: usize,
}
impl Line {
    pub(super) fn motions(
        &self,
        plan: &super::Request,
        rules: &[super::Binding],
    ) -> Result<Vec<Motion>, &'static str> {
        if self.cells.len() != plan.glyphs.len() {
            return Err("transition geometry must match the selected glyphs");
        }
        let mut bodies = Vec::new();
        let mut readings = 0;
        let mut ordinals = Vec::new();
        for (i, glyph) in plan.glyphs.iter().enumerate() {
            if glyph.0 {
                ordinals.push(readings);
                readings += 1;
            } else {
                ordinals.push(bodies.len());
                bodies.push(i);
            }
        }
        rules
            .iter()
            .map(|binding| {
                let super::Binding(id, entering, hide, _, _, _, host, individual, shared, _) =
                    binding;
                let slot = usize::try_from(*id).ok();
                let cell = slot.map_or(&self.root, |i| &self.cells[i]);
                let leader = match host {
                    Some(i) => Some(
                        *bodies
                            .get(*i)
                            .ok_or("unknown body host for lyric transition")?,
                    ),
                    None => slot,
                };
                let (leader, ordinal, count) = leader.map_or((&self.root, 0, 1), |i| {
                    (
                        &self.cells[i],
                        ordinals[i],
                        if plan.glyphs[i].0 {
                            readings
                        } else {
                            bodies.len()
                        },
                    )
                });
                let edges = cell.5.filter(|_| *shared);
                Ok(Target {
                    kind: if *entering {
                        &plan.entry.0
                    } else {
                        &plan.exit.0
                    },
                    entering: *entering,
                    hide: *hide,
                    center: cell.0,
                    baseline: leader.1,
                    centered: self.zoom || *individual,
                    right: edges.map_or(leader.3, |[_, r]| r),
                    shared_center: edges.map(|[l, r]| (l + r) / 2.),
                    body_delta: cell.4,
                    em: leader
                        .2
                        .filter(|&e| e != 0.)
                        .unwrap_or((cell.0[1] * 2.).max(1.)),
                    ordinal,
                    count,
                    height: self.height,
                    seed: self.seed,
                    row: self.row,
                }
                .motion())
            })
            .collect()
    }
}

/// # Safety
/// Input spans len bytes of JSON. Free the returned status and payload with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_transition_motions(
    ptr: *const u8,
    len: usize,
    size: *mut usize,
) -> *mut u8 {
    #[derive(Deserialize)]
    struct Batch<'a> {
        #[serde(borrow)]
        targets: Vec<Target<'a>>,
    }
    let result = serde_json::from_slice::<Batch>(slice::from_raw_parts(ptr, len))
        .map_err(|e| e.to_string())
        .map(|b| b.targets.iter().map(Target::motion).collect::<Vec<_>>());
    crate::ass::response(result, &mut *size)
}
