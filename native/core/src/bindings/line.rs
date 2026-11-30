//! Bind shaped body and ruby cells to their semantic identities before painting.
pub(crate) mod source;
use serde::{Deserialize, Serialize};
use std::{collections::HashMap, slice};
type Rect = [f64; 4];
type Span = [f64; 2];

#[derive(Deserialize)]
struct Cell {
    id: String,
    start: usize,
    end: usize,
    x: f64,
    scale: Span,
    bounds: Rect,
    ink: Option<Span>, // left and right in line coordinates
    style: Option<String>,
    visible: bool,
}
#[derive(Deserialize)]
struct Reading {
    unit: usize,
    segment: usize,
    host: usize,
    cells: Vec<Cell>,
}
#[derive(Deserialize)]
struct Unit {
    range: [usize; 2],
    timing: Vec<Span>,
}
#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Line {
    length: usize,
    id: String,
    bounds: Rect,
    timing: Vec<Span>,
    units: Vec<Unit>,
    body: Vec<Cell>,
    readings: Vec<Reading>,
    cue_edge: Option<f64>,
    #[serde(default)]
    vertical: bool,
}
#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct Glyph<'a> {
    id: &'a str,
    index: usize,
    center: Span,
    line_x: Span,
    cell_left: f64,
    source_style: Option<&'a str>,
}
#[derive(Serialize)]
struct Row<'a> {
    index: usize,
    segment: usize,
    glyphs: Vec<Glyph<'a>>,
}
#[derive(Serialize)]
struct Group<'a> {
    index: usize,
    id: String,
    pivot: Span,
    timing: Option<Span>,
    segments: Vec<String>,
    body: Vec<Glyph<'a>>,
    readings: Vec<Row<'a>>,
}
#[derive(Serialize)]
struct Plan<'a> {
    center: Span,
    timing: Option<Span>,
    groups: Vec<Group<'a>>,
    unassigned: Vec<usize>,
}
fn center([x, y, w, h]: Rect) -> Span {
    [x + w / 2., y + h / 2.]
}
fn envelope(spans: &[Span]) -> Option<Span> {
    spans
        .iter()
        .copied()
        .reduce(|a, b| [a[0].min(b[0]), a[1].max(b[1])])
}
impl Cell {
    fn target<'a>(
        &'a self,
        index: usize,
        style: Option<&'a str>,
        span: Span,
        vertical: bool,
    ) -> Result<Glyph<'a>, String> {
        let [sx, sy] = self.scale;
        if sx <= 0. || sy <= 0. {
            return Err("measured layout scale must be positive".into());
        }
        Ok(Glyph {
            id: &self.id,
            index,
            center: [
                (center(self.bounds)[0] - self.x) / sx,
                self.bounds[3] / sy / 2.,
            ],
            line_x: span.map(|x| (x - self.x) / sx),
            cell_left: if vertical {
                0.
            } else {
                (self.bounds[0] - self.x) / sx
            },
            source_style: style,
        })
    }
}
impl Line {
    fn plan(&self) -> Result<Plan<'_>, String> {
        let fallback = [self.bounds[0], self.bounds[0] + self.bounds[2]];
        let mut spans = HashMap::<Option<&str>, Span>::new();
        for cell in &self.body {
            if let Some([a, b]) = cell.ink.filter(|s| s[1] > s[0]) {
                let span = spans.entry(cell.style.as_deref()).or_insert([a, b]);
                span[0] = span[0].min(a);
                span[1] = span[1].max(b);
            }
        }
        if let Some((edge, first)) = self.cue_edge.zip(self.body.iter().find(|c| c.visible)) {
            let span = spans.entry(first.style.as_deref()).or_insert(fallback);
            span[0] = span[0].min(edge);
            span[1] = span[1].max(edge);
        }
        let mut readings = vec![Vec::new(); self.units.len()];
        for (i, row) in self.readings.iter().enumerate() {
            let Some(group) = readings.get_mut(row.unit) else {
                return Err("invalid reading unit".into());
            };
            group.push((i, row));
        }
        let bounds_of = |c: &Cell| [c.start, c.end];
        let sorted = crate::text_bounds::ranges::ordered(&self.body, bounds_of);
        let mut assigned = vec![false; self.body.len()];
        let mut groups = Vec::new();
        for (index, unit) in self.units.iter().enumerate() {
            let [a, b] = unit.range;
            if a == b {
                continue;
            }
            if a > b || b > self.length {
                return Err("text range must be a nonempty interval within the source".into());
            }
            let id = format!("{}/unit:{index}", self.id);
            let mut body = Vec::new();
            let mut bounds = None::<Rect>;
            let mut start = None;
            let mut end = None;
            for i in crate::text_bounds::ranges::candidates(&self.body, [a, b], bounds_of, sorted) {
                let cell = &self.body[i];
                if !(cell.start < b && cell.end > a) {
                    continue;
                }
                if cell.start < a || b < cell.end {
                    return Err("syllable boundary splits a shaped cluster".into());
                }
                start.get_or_insert(cell.start);
                end = Some(cell.end);
                assigned[i] = true;
                let [x, y, w, h] = cell.bounds;
                let ext = [x, y, x + w, y + h];
                bounds = Some(bounds.map_or(ext, |r| {
                    [r[0].min(x), r[1].min(y), r[2].max(x + w), r[3].max(y + h)]
                }));
                let style = cell.style.as_deref();
                body.push(cell.target(
                    i,
                    style,
                    *spans.get(&style).unwrap_or(&fallback),
                    self.vertical,
                )?);
            }
            if start != Some(a) || end != Some(b) {
                return Err("range boundary splits a shaped cluster".into());
            }
            let [l, t, r, bottom] = bounds.unwrap();
            let pivot = center([l, t, r - l, bottom - t]);
            let mut rows = Vec::new();
            for &(i, row) in &readings[index] {
                if row.segment >= unit.timing.len() {
                    return Err("invalid reading segment".into());
                }
                let style = self
                    .body
                    .iter()
                    .find(|c| c.start <= row.host && row.host < c.end)
                    .and_then(|c| c.style.as_deref());
                let span = *spans.get(&style).unwrap_or(&fallback);
                let glyphs = row
                    .cells
                    .iter()
                    .enumerate()
                    .map(|(j, c)| c.target(j, style, span, self.vertical))
                    .collect::<Result<_, _>>()?;
                rows.push(Row {
                    index: i,
                    segment: row.segment,
                    glyphs,
                });
            }
            groups.push(Group {
                index,
                pivot,
                timing: envelope(&unit.timing),
                segments: (0..unit.timing.len())
                    .map(|i| format!("{id}/segment:{i}"))
                    .collect(),
                id,
                body,
                readings: rows,
            });
        }
        Ok(Plan {
            center: center(self.bounds),
            timing: envelope(&self.timing),
            groups,
            unassigned: assigned
                .iter()
                .enumerate()
                .filter_map(|(i, &used)| (!used).then_some(i))
                .collect(),
        })
    }
}
/// # Safety
/// ptr spans len JSON bytes; free the response with kara_free_bytes using size.
#[no_mangle]
pub unsafe extern "C" fn kara_lyric_line(ptr: *const u8, len: usize, size: *mut usize) -> *mut u8 {
    let input =
        serde_json::from_slice::<Line>(slice::from_raw_parts(ptr, len)).map_err(|e| e.to_string());
    let result = input.as_ref().map_err(Clone::clone).and_then(Line::plan);
    crate::ass::response(result, &mut *size)
}
