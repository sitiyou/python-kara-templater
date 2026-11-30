//! Choose the pen and local paint layers of a traveling karaoke band.
use serde::{Deserialize, Serialize};
use std::slice;

fn opaque() -> f64 {
    1.
}
fn yes() -> bool {
    true
}

#[derive(Clone, Copy, Default, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum Mode {
    #[default]
    Color,
    Brighten,
    FollowBefore,
    FollowAfter,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct Paint {
    #[serde(default)]
    pub mode: Mode,
    #[serde(default = "opaque")]
    pub brightness: f64,
    #[serde(default)]
    pub border: f64,
    #[serde(default = "opaque")]
    pub opacity: f64,
    /// Each optional hard rim is [border, opacity], sung first, then waiting.
    #[serde(default)]
    pub rims: [Option<[f64; 2]>; 2],
    /// A reading's host supplies its primary, sung and waiting pen widths.
    pub host: Option<[f64; 3]>,
    #[serde(default)]
    pub feather: f64,
    #[serde(default)]
    pub softness: f64,
    #[serde(default = "yes")]
    pub keyed_pair: bool,
    #[serde(default = "yes")]
    pub face_compatible: bool,
    #[serde(default = "yes")]
    pub rim_compatible: bool,
    #[serde(default = "yes")]
    pub solid_face: bool,
    #[serde(default = "yes")]
    pub solid_rim: bool,
    #[serde(default)]
    pub adjustable: bool,
    #[serde(default)]
    pub shader: bool,
}

#[derive(Clone, Copy)]
pub(crate) struct Pen {
    pub replacement: Option<f64>,
    pub padding: f64,
    inside: bool,
    keep_rims: bool,
}

#[derive(Clone, Copy, PartialEq, Debug, Serialize)]
#[serde(rename_all = "camelCase")]
pub(crate) enum Action {
    Tint,
    Overlay,
    Strips,
    OutsideStrips,
    CappedStrips,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct Layer {
    pub rim: bool,
    pub paired: bool,
    pub full_height: bool,
    pub action: Action,
}

impl Paint {
    pub(crate) fn validate(&self) -> bool {
        [self.opacity, self.brightness]
            .iter()
            .all(|v| (0. ..=1.).contains(v))
            && [self.border, self.softness, self.feather]
                .iter()
                .all(|v| *v >= 0.)
            && self
                .rims
                .iter()
                .flatten()
                .all(|&[border, opacity]| border >= 0. && (0. ..=1.).contains(&opacity))
            && self.host.iter().flatten().all(|v| *v >= 0.)
    }

    pub(crate) fn pen(&self) -> Pen {
        let host = self.host.map(|[primary, sung, waiting]| {
            let reading = self.rims.map(|rim| match rim {
                Some([border, 1.]) => border,
                _ => self.border,
            });
            (
                primary,
                (sung == waiting).then_some(waiting),
                waiting + 1.5 <= reading[0].min(reading[1]),
            )
        });
        self.resolve_pen(host)
    }

    /// Source tracks use the same rim widths on body and reading. Compare the
    /// unexpanded primary pens to retain the clearance at fractional widths.
    pub(crate) fn source_pen(&self, primary: f64, rims: [f64; 2], reading: bool) -> Pen {
        let same_pen = (rims[0] == rims[1]).then_some(primary + rims[0]);
        self.resolve_pen(reading.then_some((primary, same_pen, primary + 1.5 <= self.border)))
    }

    fn resolve_pen(&self, host: Option<(f64, Option<f64>, bool)>) -> Pen {
        let mut replacement = None;
        let mut inside = false;
        let mut keep_rims = true;
        if let Some((primary, same_pen, clearance)) = host {
            if let Some(waiting) = same_pen.filter(|_| matches!(self.mode, Mode::Color)) {
                // Leave one pixel of opaque reading ink beyond the half-pixel fringe.
                inside = self.softness > 0. && self.opacity == 1. && clearance;
                if inside || self.softness == 0. {
                    replacement = Some(waiting + if inside { 0.5 } else { 0. });
                    keep_rims = false;
                }
            } else if self.softness == 0. {
                replacement = Some(primary);
            }
        }
        let mut padding = replacement.unwrap_or(self.border);
        if keep_rims {
            for [border, _] in self.rims.iter().flatten() {
                padding = padding.max(*border);
            }
        }
        Pen {
            replacement,
            padding: padding + 2.,
            inside,
            keep_rims,
        }
    }

    pub(crate) fn layers(&self, pen: Pen, transformed: bool, disjoint: bool) -> Vec<Layer> {
        if matches!(self.mode, Mode::Brighten) && self.brightness == 0. {
            return Vec::new();
        }
        let pair = self.keyed_pair && self.feather == 0. && disjoint;
        let layer = |rim, paired, solid| {
            let tint = paired
                && (self.softness > 0. || !transformed)
                && !self.adjustable
                && matches!(self.mode, Mode::Color)
                && solid;
            // A soft solid band needs one moving shader per path. Even
            // when the wipe sides cannot share a tint, a gated overlay can
            // evaluate the same front without authoring a glyph per strip.
            let soft_color = solid && self.softness > 0. && matches!(self.mode, Mode::Color);
            let action = if soft_color || self.shader || self.adjustable {
                if tint {
                    Action::Tint
                } else {
                    Action::Overlay
                }
            } else if paired && (self.softness > 0. || !transformed) {
                if transformed {
                    Action::CappedStrips
                } else {
                    Action::OutsideStrips
                }
            } else {
                Action::Strips
            };
            Layer {
                rim,
                paired,
                full_height: !transformed && paired,
                action,
            }
        };
        let mut layers = Vec::with_capacity(2);
        if pair && pen.keep_rims && self.rims.iter().all(Option::is_some) && self.rim_compatible {
            layers.push(layer(true, true, self.solid_rim));
        }
        layers.push(layer(
            false,
            pair && self.softness > 0. && !pen.inside && self.face_compatible,
            self.solid_face,
        ));
        layers
    }
}

#[derive(Deserialize)]
struct Request {
    #[serde(flatten)]
    paint: Paint,
    #[serde(default)]
    transformed: bool,
}

#[derive(Serialize)]
struct Plan {
    pen: Option<f64>,
    padding: f64,
    disjoint: Vec<Layer>,
    overlapping: Vec<Layer>,
}

/// # Safety
/// ptr spans len bytes of JSON. Release the returned status and plan with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_scanline_paint(
    ptr: *const u8,
    len: usize,
    size: &mut usize,
) -> *mut u8 {
    let result = serde_json::from_slice::<Request>(slice::from_raw_parts(ptr, len))
        .map_err(|e| e.to_string())
        .and_then(|r| {
            if !r.paint.validate() {
                return Err("invalid scanline pen, opacity or width".into());
            }
            let pen = r.paint.pen();
            Ok(Plan {
                pen: pen.replacement,
                padding: pen.padding,
                disjoint: r.paint.layers(pen, r.transformed, true),
                overlapping: r.paint.layers(pen, r.transformed, false),
            })
        });
    crate::ass::response(result, size)
}

/// Ink geometry is in layout pixels. Row limits are in glyph-local pixels.
pub(crate) struct InkGeometry {
    pub ink: [f64; 4],
    pub cell_top: f64,
    pub scale: [f64; 2],
    pub center_y: f64,
    pub tilt: f64,
}
impl InkGeometry {
    pub(crate) fn bounds(
        self,
        width: f64,
        padding: f64,
        transformed: bool,
    ) -> ([f64; 2], [f64; 2]) {
        let [x, y, w, h] = self.ink;
        let expand = self.tilt.abs() * (y - self.center_y).abs().max((y + h - self.center_y).abs());
        let left = x - expand;
        let extent = w + 2. * expand;
        let reach = width / 2. + padding * self.scale[0];
        let vertical_pad = if transformed { 0. } else { padding };
        (
            [left - reach, left + extent + reach],
            [
                (y - self.cell_top) / self.scale[1] - vertical_pad,
                (y + h - self.cell_top) / self.scale[1] + vertical_pad,
            ],
        )
    }
}
