//! Choose backing layers and their common sweep margin for a painted glyph.
use serde::{Deserialize, Serialize};
use std::slice;

pub(crate) fn opaque() -> f64 {
    1.
}

#[derive(Clone, Copy, Default, Deserialize)]
pub(crate) struct Glow {
    pub color: u32,
    #[serde(default)]
    pub border: f64,
    #[serde(default)]
    pub blur: f64,
    #[serde(default = "opaque")]
    pub opacity: f64,
}

#[derive(Clone, Copy, Default, Deserialize)]
pub(crate) struct Rim {
    pub color: u32,
    pub width: f64,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct Paint {
    #[serde(default)]
    pub border: f64,
    #[serde(default)]
    pub blur: f64,
    #[serde(default)]
    pub shadow_x: f64,
    #[serde(default = "opaque")]
    pub opacity: f64,
    #[serde(default)]
    pub rim_width: f64,
    pub glow: Option<Glow>,
}

impl Paint {
    pub(crate) fn margin(&self) -> f64 {
        let face = self.border + self.rim_width + 4. * self.blur + self.shadow_x.abs() + 4.;
        self.glow
            .map_or(face, |g| face.max(g.border + 4. * g.blur + 4.))
    }

    fn glow_opacity(&self) -> Option<f64> {
        self.glow.map(|g| self.opacity * g.opacity)
    }
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct Request {
    pub layers: Vec<Paint>,
    #[serde(default)]
    pub tilt: f64,
    #[serde(default = "opaque")]
    pub scale: f64,
    #[serde(default)]
    pub blend_glow: bool,
    pub stack: Option<Stack>,
}

#[derive(Deserialize)]
pub(crate) struct ProjectedHighlight {
    pub priority: i64,
    pub passes: Vec<(f64, f64, bool)>,
}

/// A timed wipe partitions both paints directly. Projected highlights may need
/// several disjoint strips per paint, including the waiting complement.
#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub(crate) enum Stack {
    Wipe,
    Projected {
        body: [f64; 2],
        highlights: Vec<ProjectedHighlight>,
    },
}

#[derive(Serialize)]
pub(crate) struct PaintSlots {
    pub paint: usize,
    pub regions: usize,
    pub stride: usize,
    pub face: u64,
    pub rim: Option<u64>,
    pub glow: Option<u64>,
}

impl Stack {
    fn slots(&self, layers: &[Layer], blended: bool) -> Result<Vec<PaintSlots>, String> {
        let mut order: Vec<_> = (0..layers.len()).collect();
        let (waiting, sung) = match self {
            Self::Wipe if layers.len() == 2 => (1, 1),
            Self::Wipe => return Err("a timed wipe needs waiting and sung paint".into()),
            Self::Projected {
                body: [left, right],
                highlights,
            } => {
                if left > right || highlights.len() != layers.len() - 1 {
                    return Err(
                        "projected highlights must match the paint layers and body range".into(),
                    );
                }
                if highlights
                    .iter()
                    .any(|h| h.passes.is_empty() || h.passes.iter().any(|(a, b, _)| a > b))
                {
                    return Err("a projected highlight needs ordered pass bounds".into());
                }
                order[1..].sort_by_key(|&i| highlights[i - 1].priority);
                match highlights.as_slice() {
                    [ProjectedHighlight { passes, .. }]
                        if passes.iter().all(|(a, _, rev)| !rev && a <= left)
                            || passes.iter().all(|(_, b, rev)| *rev && b >= right) =>
                    {
                        (1, 1)
                    }
                    _ => {
                        let count =
                            (2 * highlights.iter().map(|h| h.passes.len()).sum::<usize>()).max(1);
                        (count + 1, count)
                    }
                }
            }
        };
        let mut next_slot = 0u64;
        order
            .into_iter()
            .map(|paint| {
                let style = &layers[paint];
                let has_rim = style.rim_border.is_some();
                let has_glow = style.glow_opacity.is_some() && (paint == 0 || !blended);
                let regions = if paint == 0 { waiting } else { sung };
                let stride = 1 + usize::from(has_rim) + usize::from(has_glow);
                let face = next_slot;
                // Compact plans can describe more draws than fit in Wasm32
                // address space. Slot indices travel as exact JS integers.
                next_slot = (regions as u64)
                    .checked_mul(stride as u64)
                    .and_then(|count| face.checked_add(count))
                    .filter(|&end| end <= 1 << 53)
                    .ok_or("highlight stack exceeds exact draw indices")?;
                Ok(PaintSlots {
                    paint,
                    regions,
                    stride,
                    face,
                    rim: has_rim.then_some(face + 1),
                    glow: has_glow.then_some(face + 1 + u64::from(has_rim)),
                })
            })
            .collect()
    }
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct Layer {
    pub rim_border: Option<f64>,
    pub glow_opacity: Option<f64>,
}
#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct Plan {
    pub padding: f64,
    pub glow_layer: i32,
    pub backed: bool,
    pub blend: Option<[f64; 2]>,
    pub layers: Vec<Layer>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub stack: Option<Vec<PaintSlots>>,
}

impl Request {
    pub(crate) fn plan(&self) -> Result<Plan, String> {
        if self.scale <= 0. || self.layers.is_empty() {
            return Err("highlight paint needs a base layer and positive scale".into());
        }
        let mut margin = 0f64;
        let mut has_rim = false;
        let mut backed = false;
        let mut layers = Vec::with_capacity(self.layers.len());
        for paint in &self.layers {
            if paint.rim_width < 0.
                || paint.border < 0.
                || paint.blur < 0.
                || !(0. ..=1.).contains(&paint.opacity)
                || paint.glow.is_some_and(|g| {
                    !(0. ..=1.).contains(&g.opacity) || g.border < 0. || g.blur < 0.
                })
            {
                return Err("invalid highlight paint width, blur or opacity".into());
            }
            margin = margin.max(paint.margin());
            has_rim |= paint.rim_width > 0.;
            backed |= paint.glow.is_some();
            layers.push(Layer {
                rim_border: (paint.rim_width > 0.).then_some(paint.border + paint.rim_width),
                glow_opacity: paint.glow_opacity(),
            });
        }
        let blend = match self.layers.as_slice() {
            [before, after] if self.blend_glow => before.glow.zip(after.glow).and_then(|(a, b)| {
                let alphas = [before.opacity * a.opacity, after.opacity * b.opacity];
                (a.blur > 0.
                    && a.blur == b.blur
                    && a.border == b.border
                    && (alphas[0] != alphas[1] || (alphas[0] > 0. && a.color != b.color)))
                    .then_some(alphas)
            }),
            _ => None,
        };
        let padding = margin * (1. + self.tilt.abs()) / self.scale;
        if !padding.is_finite() {
            return Err("nonfinite highlight paint margin".into());
        }
        Ok(Plan {
            padding,
            glow_layer: -1 - i32::from(has_rim),
            backed: backed || has_rim,
            blend,
            stack: self
                .stack
                .as_ref()
                .map(|s| s.slots(&layers, blend.is_some()))
                .transpose()?,
            layers,
        })
    }
}

/// # Safety
/// Input spans len bytes of JSON. Release the returned status and payload using kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_highlight_paint(
    ptr: *const u8,
    len: usize,
    size: *mut usize,
) -> *mut u8 {
    let result = serde_json::from_slice::<Request>(slice::from_raw_parts(ptr, len))
        .map_err(|e| e.to_string())
        .and_then(|request| request.plan());
    crate::ass::response(result, &mut *size)
}
