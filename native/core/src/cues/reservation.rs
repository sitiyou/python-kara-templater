//! Place independent cues against the occupied boxes of a lyric row and release inline space.
use super::{Point, Rect, Result};
use serde::Deserialize;

#[derive(Clone, Copy, Deserialize)]
#[serde(rename_all = "lowercase")]
pub(crate) enum Edge {
    Above,
    Below,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct Row {
    pub bounds: Rect,
    pub obstacles: Vec<Rect>,
    #[serde(default)]
    pub inline: Vec<Rect>,
    #[serde(default)]
    pub edges: Vec<(Edge, Point, f64)>,
    #[serde(default)]
    pub right_to_left: bool,
}

impl Row {
    pub fn place(mut self) -> Result<(Rect, Vec<Point>)> {
        let [left, top, width, height] = self.bounds;
        let bounds = crate::text_bounds::union(
            std::iter::once(self.bounds).chain(self.inline.iter().copied()),
        )
        .unwrap();
        self.obstacles.extend(self.inline);
        let mut occupied = vec![bounds];
        let mut origins = Vec::new();
        for (edge, [w, h], gap) in self.edges {
            if w < 0. || h < 0. || gap < 0. {
                return Err("invalid cue dimensions or gap");
            }
            let centered = (left + width / 2.) - w / 2.;
            let x = if self.right_to_left {
                (left + width - w).max(centered)
            } else {
                left.min(centered)
            };
            let under = self
                .obstacles
                .iter()
                .filter(|b| b[0] < x + w && x < b[0] + b[2]);
            let y = match edge {
                Edge::Above => under.map(|b| b[1]).reduce(f64::min).unwrap_or(top) - gap - h,
                Edge::Below => {
                    under
                        .map(|b| b[1] + b[3])
                        .reduce(f64::max)
                        .unwrap_or(top + height)
                        + gap
                }
            };
            self.obstacles.push([x, y, w, h]);
            occupied.push([x, y, w, h]);
            origins.push([x, y]);
        }
        Ok((
            crate::text_bounds::union(occupied.into_iter()).unwrap(),
            origins,
        ))
    }
}

