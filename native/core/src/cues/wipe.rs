//! Complementary local rectangle masks across a row of countdown symbols.
use super::{ClockPlan, Point, Rect, Result};
use crate::path;
use serde::{Deserialize, Serialize};
use std::{collections::BTreeMap, rc::Rc};

#[derive(Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct StepWipe {
    path: String,
    size: f64,
    advance: f64,
    pub(super) reserve: Point,
    offset: Point,
    feather: f64,
}

pub(crate) struct StepPlan {
    pub(crate) shape: Rc<Vec<path::Contour>>,
    pub(crate) advance: f64,
    pub(crate) offset: Point,
    pub(crate) feather: f64,
    pub(crate) boundaries: Vec<f64>,
}

impl StepWipe {
    pub(super) fn plan(
        self,
        clock: ClockPlan,
        paths: &BTreeMap<String, Vec<path::Contour>>,
    ) -> Result<StepPlan> {
        if self.advance <= 0. || self.feather < 0. || self.reserve.iter().any(|v| *v <= 0.) {
            return Err("invalid step wipe spacing, reservation or feather");
        }
        let path = paths.get(&self.path).ok_or("unregistered step wipe path")?;
        let placed = path::guide::place(path, self.size, 0., self.advance)?;
        Ok(StepPlan {
            shape: Rc::new(placed.path),
            advance: placed.advance,
            offset: self.offset,
            feather: self.feather,
            boundaries: clock.steps,
        })
    }
}

#[derive(Default, Clone, Deserialize)]
#[serde(rename_all = "snake_case")]
enum Direction {
    #[default]
    LeftToRight,
    RightToLeft,
    TopToBottom,
    BottomToTop,
}
#[derive(Default, Clone, Deserialize)]
#[serde(rename_all = "lowercase")]
enum Progress {
    #[default]
    Continuous,
    Stepped,
}
#[derive(Clone, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub(super) struct Wipe {
    pub shape: Option<String>,
    pub path: Option<String>,
    size: Option<f64>,
    #[serde(default = "super::default_size_ratio")]
    size_ratio: f64,
    pub host_size: Option<f64>,
    pub host_border: Option<f64>,
    borders: Option<Point>,
    #[serde(skip)]
    pub(super) rim: f64,
    #[serde(skip)]
    pub(super) hard_glow: f64,
    #[serde(skip)]
    pub(super) clip_pad: f64,
    ink: Option<Rect>,
    count: Option<usize>,
    spacing: Option<f64>,
    #[serde(default)]
    direction: Direction,
    #[serde(default)]
    progress: Progress,
    #[serde(skip)]
    pub lifetime: Point,
    #[serde(skip)]
    pub steps: Vec<f64>,
}
#[derive(Serialize)]
pub(super) struct Icon {
    pub x: f64,
    pub center: f64,
    pub clips: [Vec<(f64, Rect)>; 2],
}
#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub(super) struct Plan {
    pub size: Point,
    pub ink_center_y: f64,
    pub bounds: Rect,
    pub borders: Point,
    pub keys: Vec<Point>,
    pub icons: Vec<Icon>,
}
impl Direction {
    fn split(&self, [l, t, r, b]: Rect, p: f64, x: f64) -> [Rect; 2] {
        let mut halves = [[l, t, r, b]; 2];
        let (from, to, waiting, sung) = match self {
            Self::LeftToRight => (l, r, 0, 2),
            Self::RightToLeft => (r, l, 2, 0),
            Self::TopToBottom => (t, b, 1, 3),
            Self::BottomToTop => (b, t, 3, 1),
        };
        let edge = from * (1. - p) + to * p;
        halves[0][waiting] = edge;
        halves[1][sung] = edge;
        for rect in &mut halves {
            rect[0] -= x;
            rect[2] -= x;
        }
        halves
    }
}
impl Wipe {
    pub fn plan(&self, default_count: usize, unit_path: Option<&[path::Contour]>) -> Result<Plan> {
        let count = self.count.unwrap_or(default_count);
        let [first, end] = self.lifetime;
        let host = self.host_size.unwrap_or(crate::DEFAULT_LYRIC_SIZE);
        if first < 0.
            || end <= first
            || count == 0
            || self.spacing.is_some_and(|gap| gap < 0.)
            || self.size_ratio <= 0.
            || host <= 0.
            || self.size.is_some_and(|v| v <= 0.)
        {
            return Err("invalid wipe cue timing or dimensions");
        }
        let size = self
            .size
            .unwrap_or_else(|| (host * self.size_ratio + 0.5).floor().max(4.));
        let ink = match (self.ink, unit_path) {
            (Some(rect), _) => rect,
            (None, Some(contours)) => path::bounds(contours).map(|v| v * size),
            (None, None) => path::bounds(&path::icon::make(
                self.shape.as_deref().unwrap_or("circle"),
                size,
                size,
            )?),
        };
        if ink.iter().any(|v| !v.is_finite()) {
            return Err("wipe cue path must have finite bounds");
        }
        let border = self
            .host_border
            .map_or(8., |b| (2. * b * (size / host) + 0.5).floor())
            .min((size / 2.).floor())
            / 2.;
        let borders = self.borders.unwrap_or([border; 2]);
        if borders.iter().any(|r| *r < 0.) {
            return Err("negative cue border");
        }
        let [ix, iy, iw, ih] = ink;
        let scale = size / host;
        let outline = (borders[0].max(borders[1]) + self.rim * scale).max(self.hard_glow * scale);
        // A narrow icon can already have enough space inside its nominal canvas.
        // An explicit spacing is the authored gap between canvases (including zero).
        let pitch = self
            .spacing
            .map_or_else(|| size.max(iw + 2. * outline + size / 8.), |gap| size + gap);
        let width = size + (count - 1) as f64 * pitch;
        let pad = outline + self.clip_pad * scale + 1.;
        let side = if count > 1 {
            pad.max((pitch - size) / 2.)
        } else {
            pad
        };
        let (l, t) = (ix.min(0.) - side, iy.min(0.) - pad);
        let w = width - size + size.max(ix + iw) - ix.min(0.) + 2. * side;
        let h = size.max(iy + ih) - iy.min(0.) + 2. * pad;
        let bounds = [l, t, l + w, t + h];
        let keys = match self.progress {
            Progress::Continuous => vec![[0., 0.], [end - first, 1.]],
            Progress::Stepped => {
                let steps = self.steps.len() - 1;
                let mut keys = Vec::new();
                for (i, time) in self.steps[..steps].iter().enumerate() {
                    keys.push([time - first, i as f64 / steps as f64]);
                    keys.push([time - first, (i + 1) as f64 / steps as f64]);
                }
                keys.push([end - first, 1.]);
                keys
            }
        };
        let mut icons = Vec::new();
        icons
            .try_reserve(count)
            .map_err(|_| "too many cue symbols")?;
        for i in 0..count {
            let x = i as f64 * pitch;
            let center = match self.direction {
                Direction::LeftToRight | Direction::RightToLeft => (x + size / 2. - l) / w,
                _ => (size / 2. - t) / h,
            };
            let center = if matches!(
                self.direction,
                Direction::RightToLeft | Direction::BottomToTop
            ) {
                1. - center
            } else {
                center
            };
            let mut clips = [Vec::new(), Vec::new()];
            for &[s, p] in &keys {
                let [waiting, sung] = self.direction.split(bounds, p, x);
                clips[0].push((s, waiting));
                clips[1].push((s, sung));
            }
            icons.push(Icon { x, center, clips });
        }
        Ok(Plan {
            size: [width, size],
            ink_center_y: iy + ih / 2.,
            bounds,
            borders,
            keys,
            icons,
        })
    }
}
