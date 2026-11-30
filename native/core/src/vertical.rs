//! Stack body cells vertically and distribute reading fragments across their hosts.
use serde::{Deserialize, Serialize};
type Rect = [f64; 4];

#[derive(Deserialize)]
pub(crate) struct Cell {
    pub text: String,
    pub start: usize,
    pub end: usize,
    pub position: [f64; 2],
    pub ink: Option<Rect>,
    pub advance: f64,
    pub ascent: f64,
    #[serde(default)]
    pub guide: bool,
}
#[derive(Deserialize)]
pub(crate) struct Reading {
    pub start: usize,
    pub end: usize,
    pub cells: Vec<Cell>,
}
#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct Layout {
    pub body: Vec<Cell>,
    pub readings: Vec<Reading>,
    pub cell_width: f64,
    pub cell_height: f64,
    pub ruby_width: f64,
    pub ruby_gap: f64,
}
#[derive(Serialize)]
pub(crate) struct Placed {
    pub bounds: Rect,
    pub position: [f64; 2],
    pub rotation: f64,
    pub ink: Option<Rect>,
}
#[derive(Serialize)]
pub(crate) struct Plan {
    pub body: Vec<Placed>,
    pub readings: Vec<Option<Vec<Placed>>>,
}

fn turn([x, y]: [f64; 2]) -> [f64; 2] {
    let cosine = std::f64::consts::FRAC_PI_2.cos();
    [x * cosine - y, x + y * cosine]
}
impl Cell {
    fn place(&self, bounds: Rect) -> Placed {
        let [x, y, w, h] = bounds;
        let center = [x + w / 2., y + h / 2.];
        let guide = self.ink.filter(|_| self.guide);
        let glyph = |set: &str| self.text.chars().count() == 1 && set.contains(self.text.as_str());
        let rotated =
            guide.is_none() && glyph("ーｰ—―‐‑‒–〜～→←（）()「」『』【】〔〕［］｛｝〈〉《》[]{}<>");
        let position = if let Some([left, top, width, height]) = guide {
            [
                self.position[0] + (center[0] - (left + width / 2.)),
                self.position[1] + (center[1] - (top + height / 2.)),
            ]
        } else {
            let px = center[0] - self.advance.round_ties_even() / 2.;
            let py = y + self.ascent.round_ties_even() - self.ascent;
            if rotated {
                let [dx, dy] = turn([px - center[0], py - center[1]]);
                [center[0] + dx, center[1] + dy]
            } else {
                let shift = if glyph("、。，．") {
                    0.28
                } else if glyph("ぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶ")
                {
                    0.10
                } else {
                    0.
                };
                [px + w * shift, py - h * shift]
            }
        };
        let ink = self.ink.map(|[l, t, w, h]| {
            let point = |x, y| {
                let d = [x - self.position[0], y - self.position[1]];
                let [x, y] = if rotated { turn(d) } else { d };
                [position[0] + x, position[1] + y]
            };
            let [a, b] = point(l, t);
            let [c, d] = point(l + w, t + h);
            [a.min(c), b.min(d), (c - a).abs(), (d - b).abs()]
        });
        Placed {
            bounds,
            position,
            rotation: if rotated { 90. } else { 0. },
            ink,
        }
    }
}
impl Layout {
    pub fn plan(&self) -> Result<Plan, &'static str> {
        if self.cell_height <= 0. || self.cell_width < 0. || self.ruby_width < 0. {
            return Err("invalid vertical cell dimensions");
        }
        let body = self
            .body
            .iter()
            .enumerate()
            .map(|(i, c)| {
                c.place([
                    -self.cell_width / 2.,
                    i as f64 * self.cell_height,
                    self.cell_width,
                    self.cell_height,
                ])
            })
            .collect();
        let x = ((self.cell_width + self.ruby_width) / 2. + self.ruby_gap).round_ties_even()
            - self.ruby_width / 2.;
        let mut readings = Vec::new();
        for group in self
            .readings
            .chunk_by(|a, b| a.start == b.start && a.end == b.end)
        {
            let n = group.iter().map(|r| r.cells.len()).sum::<usize>();
            let mut hosts = self
                .body
                .iter()
                .enumerate()
                .filter(|(_, c)| c.start < group[0].end && group[0].start < c.end);
            let Some((first, _)) = hosts.next().filter(|_| n != 0) else {
                readings.resize_with(readings.len() + group.len(), || None);
                continue;
            };
            let last = hosts.next_back().map_or(first, |(i, _)| i);
            let top = first as f64 * self.cell_height;
            let step = (last as f64 * self.cell_height + self.cell_height - top) / n as f64;
            let mut j = 0;
            for r in group {
                readings.push(Some(
                    r.cells
                        .iter()
                        .map(|c| {
                            let y = (top + j as f64 * step).round_ties_even();
                            j += 1;
                            c.place([x, y, self.ruby_width, step.round_ties_even().max(1.)])
                        })
                        .collect(),
                ));
            }
        }
        Ok(Plan { body, readings })
    }
}

/// # Safety
/// Input spans len JSON bytes and out is writable. Free the returned status-prefixed bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_vertical_layout(
    ptr: *const u8,
    len: usize,
    out: *mut usize,
) -> *mut u8 {
    let result = serde_json::from_slice::<Layout>(std::slice::from_raw_parts(ptr, len))
        .map_err(|e| e.to_string())
        .and_then(|r| {
            r.plan()
                .map(|p| serde_json::json!(p))
                .map_err(str::to_owned)
        });
    super::ass::response(result, &mut *out)
}
