//! Complementary local rectangle masks across a row of countdown symbols.
use super::{Point, Rect, Result};
use crate::{front, path};
use serde::{Deserialize, Serialize};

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
fn half() -> f64 {
    0.5
}
fn one() -> usize {
    1
}
#[derive(Clone, Deserialize)]
#[serde(rename_all = "camelCase")]
pub(super) struct Wipe {
    pub shape: Option<String>,
    size: Option<f64>,
    #[serde(default = "half")]
    size_ratio: f64,
    pub host_size: Option<f64>,
    pub host_border: Option<f64>,
    borders: Option<Point>,
    ink: Option<Rect>,
    #[serde(default = "one")]
    count: usize,
    #[serde(default)]
    spacing: f64,
    #[serde(default)]
    direction: Direction,
    #[serde(default)]
    progress: Progress,
    front: Option<Vec<Point>>,
    #[serde(default)]
    pub lifetime: Point,
    #[serde(default)]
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
    pub fn plan(&self) -> Result<Plan> {
        let [first, end] = self.lifetime;
        let host = self.host_size.unwrap_or(100.);
        if first < 0.
            || end <= first
            || self.count == 0
            || self.spacing < 0.
            || self.size_ratio <= 0.
            || host <= 0.
            || self.size.is_some_and(|v| v <= 0.)
        {
            return Err("invalid wipe cue timing or dimensions");
        }
        let size = self
            .size
            .unwrap_or_else(|| (host * self.size_ratio + 0.5).floor().max(4.));
        let ink = match self.ink {
            Some(rect) => rect,
            None => path::bounds(&path::icon::make(
                self.shape.as_deref().unwrap_or("circle"),
                size,
                size,
            )?),
        };
        let border = self
            .host_border
            .map_or(8., |b| (2. * b * (size / host) + 0.5).floor())
            .min((size / 2.).floor())
            / 2.;
        let borders = self.borders.unwrap_or([border; 2]);
        if borders.iter().any(|r| *r < 0.) {
            return Err("negative cue border");
        }
        let pad = borders[0].max(borders[1]) + 1.;
        let side = if self.count > 1 {
            pad.max(self.spacing / 2.)
        } else {
            pad
        };
        let width = size * self.count as f64 + self.spacing * (self.count - 1) as f64;
        let [ix, iy, iw, ih] = ink;
        let (l, t) = (ix.min(0.) - side, iy.min(0.) - pad);
        let w = width - size + size.max(ix + iw) - ix.min(0.) + 2. * side;
        let h = size.max(iy + ih) - iy.min(0.) + 2. * pad;
        let bounds = [l, t, l + w, t + h];
        let mut keys = if let Some(keys) = &self.front {
            keys.clone()
        } else {
            match self.progress {
                Progress::Continuous => vec![[0., 0.], [end - first, 1.]],
                Progress::Stepped => {
                    if self.steps.len() < 2 {
                        return Err("a stepped cue needs at least two boundaries");
                    }
                    let count = self.steps.len() - 1;
                    let mut keys = vec![[0., 0.]];
                    for (i, s) in self.steps[..count].iter().enumerate() {
                        if i > 0 {
                            keys.push([s - first, i as f64 / count as f64]);
                        }
                        keys.push([s - first, (i + 1) as f64 / count as f64]);
                    }
                    keys
                }
            }
        };
        front::prepare(&mut keys)?;
        let keys = front::window(&keys, end - first);
        if keys.iter().any(|k| !(0. ..=1.).contains(&k[1])) {
            return Err("cue front position must be in 0..1");
        }
        let mut icons = Vec::new();
        icons
            .try_reserve(self.count)
            .map_err(|_| "too many cue symbols")?;
        for i in 0..self.count {
            let x = i as f64 * (size + self.spacing);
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
