//! Arrange horizontal furigana above shaped body cells, retaining logical order.
mod measured;
pub(crate) mod source;
use super::{cells::Clearance, text_bounds::union};
use serde::Deserialize;
use serde_json::{json, Value};
use std::collections::HashSet;

type Rect = [f64; 4];
fn center(r: Rect) -> f64 {
    r[0] + r[2] / 2.
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Cell {
    start: usize,
    end: usize,
    bounds: Rect,
    ink: Option<Rect>,
    #[serde(default)]
    border: f64,
    #[serde(default)]
    baseline: f64, // Absolute in the initial layout.
    italic_scale: Option<[f64; 2]>,
    // Per-step displacements preserve the pen coordinates of editable glyphs.
    #[serde(skip)]
    placement: [f64; 5], // reading fragment x, hard clearance, group x/y, RTL reflection x
}
impl Cell {
    fn spacing_input(&self, em: f64, spacing: f64, kind: f64) -> crate::cells::Cell {
        let ink = self.ink.unwrap_or([0.; 4]);
        crate::cells::Cell {
            left: self.bounds[0],
            width: self.bounds[2],
            ink_left: ink[0],
            ink_width: ink[2],
            ink: f64::from(self.ink.is_some()),
            em,
            spacing,
            border: self.border,
            kind,
        }
    }
    fn space(&mut self, position: &mut [f64; 2], p: &crate::cells::Positioned, studio: bool) {
        self.move_by(p.delta, 0.);
        self.move_by(p.clearance, 0.);
        if studio {
            self.bounds[0] = p.left;
            self.bounds[2] = p.width;
        }
        position[0] += p.delta;
        position[0] += p.clearance;
    }
    fn placed(&self, pen: [f64; 2], gap: f64, rtl: bool) -> ([f64; 2], f64) {
        let [cursor, clear, dx, dy, reflect] = self.placement;
        let gap = if clear == 0. { gap } else { clear };
        (
            [pen[0] + cursor + clear + dx + reflect, pen[1] + dy],
            if rtl { -gap } else { gap },
        )
    }
    fn move_by(&mut self, x: f64, y: f64) {
        self.bounds[0] += x;
        self.bounds[1] += y;
        if let Some(r) = self.ink.as_mut() {
            r[0] += x;
            r[1] += y;
        }
    }
    fn move_group(&mut self, x: f64, y: f64) {
        self.placement[2] = x;
        self.placement[3] = y;
        self.move_by(x, y);
    }
    fn hard(&self, options: &Options) -> Option<Rect> {
        let [x, y, w, h] = self.ink?;
        let edge = self.edge(options);
        Some([x - edge, y - edge, w + 2. * edge, h + 2. * edge])
    }
    fn edge(&self, options: &Options) -> f64 {
        options
            .reserved_border
            .max(self.border + options.secondary_width)
    }
}

#[derive(Deserialize)]
struct Row {
    bounds: Rect,
    cells: Vec<Cell>,
}
impl Row {
    fn bounds(&mut self) {
        self.bounds = union(self.cells.iter().map(|c| c.bounds)).unwrap_or([0.; 4]);
    }
    fn reflect(&mut self, axis: f64) {
        for c in &mut self.cells {
            let dx = 2. * (axis - center(c.bounds));
            c.move_by(dx, 0.);
            c.placement[4] = dx;
        }
        self.bounds[0] = 2. * axis - (self.bounds[0] + self.bounds[2]);
    }
    fn result(&self) -> Value {
        json!({"bounds":self.bounds,"placements":self.cells.iter().map(|c|c.placement).collect::<Vec<_>>()})
    }
}
#[derive(Deserialize)]
struct Reading {
    unit: usize,
    #[serde(flatten)]
    row: Row,
}
#[derive(Deserialize)]
struct Unit {
    start: usize,
    end: usize,
    #[serde(default)]
    join: bool,
    #[serde(default)]
    spill: bool,
}
fn default_gap() -> f64 {
    6.
}
#[derive(Clone, Deserialize)]
#[serde(rename_all = "camelCase")]
struct Options {
    #[serde(default = "default_gap")]
    ruby_gap: f64,
    #[serde(default)]
    group_baseline: bool,
    #[serde(default)]
    right_to_left: bool,
    min_outline_gap: Option<f64>,
    #[serde(default)]
    reserved_border: f64,
    #[serde(default)]
    secondary_width: f64,
}
#[derive(Deserialize)]
struct Layout {
    body: Row,
    readings: Vec<Reading>,
    units: Vec<Unit>,
    #[serde(flatten)]
    options: Options,
}

fn optical<'a>(items: impl Iterator<Item = &'a Cell> + Clone, top: bool, rtl: bool) -> f64 {
    let boxes = items.clone().filter_map(|c| {
        let mut ink = c.ink?;
        let mut dx = c.italic_scale.map_or(0., |[sx, sy]| {
            (if top { 0.1 } else { -0.1 }) * ink[3] * sx / sy
        });
        if rtl {
            dx = 2. * (center(c.bounds) - center(ink)) - dx;
        }
        ink[0] += dx;
        Some(ink)
    });
    center(
        union(boxes)
            .or_else(|| union(items.map(|c| c.bounds)))
            .unwrap_or([0.; 4]),
    )
}

fn spill(
    body: f64,
    reading: f64,
    spillback: bool,
    previous: Option<f64>,
) -> (f64, f64, Option<f64>) {
    if reading == 0. {
        return (0., 0., previous.filter(|&p| p > 0.).map(|p| p - body));
    }
    let shift = previous.unwrap_or(0.).max(0.);
    let excess = reading - body;
    if excess <= 0. {
        (shift, -excess / 2., Some(excess / 2.))
    } else if spillback {
        (
            shift + if previous.is_some() { excess / 2. } else { 0. },
            -excess / 2.,
            Some(excess / 2.),
        )
    } else {
        (shift, 0., Some(excess))
    }
}

struct Group {
    start: usize,
    end: usize,
    readings: std::ops::Range<usize>,
    spill: bool,
}
impl Layout {
    fn groups(&self) -> Result<Vec<Group>, &'static str> {
        let boundaries: HashSet<_> = self.body.cells.iter().map(|c| c.start).collect();
        let mut groups: Vec<Group> = Vec::new();
        let mut next = 0;
        let mut end = 0;
        for (i, u) in self.units.iter().enumerate() {
            if u.start != end || u.end < u.start {
                return Err("lyric units must cover contiguous body ranges");
            }
            end = u.end;
            let first = next;
            while self.readings.get(next).is_some_and(|r| r.unit == i) {
                next += 1;
            }
            let readings = first..next;
            if let Some(g) = groups.last_mut() {
                if (!readings.is_empty() && !g.readings.is_empty() && u.join)
                    || (readings.is_empty()
                        && g.readings.is_empty()
                        && !boundaries.contains(&u.start))
                {
                    g.end = end;
                    g.readings.end = next;
                    g.spill |= u.spill;
                    continue;
                }
            }
            groups.push(Group {
                start: u.start,
                end,
                readings,
                spill: u.spill,
            });
        }
        if next != self.readings.len() || self.body.cells.last().is_some_and(|c| c.end != end) {
            return Err("invalid reading or body range");
        }
        Ok(groups)
    }
    fn baseline(&self) -> Option<f64> {
        if self.options.group_baseline || self.readings.is_empty() {
            return None;
        }
        let top = self
            .body
            .cells
            .iter()
            .filter_map(|c| c.hard(&self.options).map(|r| r[1]))
            .reduce(f64::min)
            .unwrap_or(self.body.bounds[1]);
        let descent = self
            .readings
            .iter()
            .flat_map(|r| &r.row.cells)
            .filter_map(|c| c.hard(&self.options).map(|r| r[1] + r[3] - c.baseline))
            .reduce(f64::max)
            .unwrap_or(0.);
        Some(top - self.options.ruby_gap - descent)
    }
    fn arrange(&mut self) -> Result<Rect, &'static str> {
        let o = &self.options;
        if o.reserved_border < 0.
            || o.secondary_width < 0.
            || o.min_outline_gap.is_some_and(|g| g < 0.)
        {
            return Err("outline clearance must be nonnegative");
        }
        for c in self
            .body
            .cells
            .iter()
            .chain(self.readings.iter().flat_map(|r| &r.row.cells))
        {
            if c.end <= c.start
                || c.bounds[2] < 0.
                || c.bounds[3] < 0.
                || c.italic_scale.is_some_and(|[x, y]| x <= 0. || y <= 0.)
            {
                return Err("invalid measured glyph cell");
            }
        }
        let common = self.baseline();
        let groups = self.groups()?;
        let (mut shift, mut carry, mut prev_right, mut prev_ruby, mut prev_optical) =
            (0., None, 0., None::<f64>, false);
        let mut next_body = 0;
        for g in groups {
            if g.start == g.end {
                continue;
            }
            let first = next_body;
            while self
                .body
                .cells
                .get(next_body)
                .is_some_and(|c| c.start < g.end)
            {
                next_body += 1
            }
            let hosts = &mut self.body.cells[first..next_body];
            if hosts.first().is_none_or(|c| c.start != g.start)
                || hosts.last().is_none_or(|c| c.end != g.end)
            {
                return Err("range boundary splits a shaped cluster");
            }
            let b = union(hosts.iter().map(|c| c.bounds)).unwrap();
            let readings = &mut self.readings[g.readings];
            let mut cursor = 0.;
            let mut clearance = Clearance::default();
            for r in readings.iter_mut() {
                let advance = r.row.bounds[2];
                for c in &mut r.row.cells {
                    c.placement[0] = cursor;
                    c.move_by(cursor, 0.);
                    if let (Some(gap), Some(ink)) = (o.min_outline_gap, c.ink) {
                        let left = if o.right_to_left {
                            2. * center(c.bounds) - (ink[0] + ink[2])
                        } else {
                            ink[0]
                        };
                        clearance.place(left, ink[2], c.edge(o), gap);
                    }
                    let dx = clearance.shift();
                    c.placement[1] = dx;
                    c.move_by(dx, 0.);
                }
                cursor += advance;
                r.row.bounds();
            }
            let width = union(readings.iter().map(|r| r.row.bounds)).map_or(0., |b| b[2]);
            if let Some(s) = &mut carry {
                if *s > 0. {
                    *s -= (b[0] - prev_right).max(0.);
                }
            }
            let (extra, mut offset, remaining) = spill(b[2], width, g.spill, carry);
            carry = remaining;
            shift += extra;
            let items = readings.iter().flat_map(|r| r.row.cells.iter());
            let align_ink = width > 0.
                && width <= b[2]
                && hosts
                    .iter()
                    .chain(items.clone())
                    .any(|c| c.italic_scale.is_some());
            if align_ink {
                offset = optical(hosts.iter(), true, o.right_to_left)
                    - b[0]
                    - optical(items.clone(), false, o.right_to_left);
            }
            if let Some(gap) = o.min_outline_gap {
                let ink = union(items.filter_map(|c| {
                    let mut ink = c.hard(o)?;
                    if o.right_to_left {
                        ink[0] = 2. * center(c.bounds) - (ink[0] + ink[2]);
                    }
                    Some(ink)
                }));
                if let Some(ink) = ink {
                    let mut x = b[0] + shift + offset;
                    if let Some(right) = prev_ruby.filter(|_| align_ink || prev_optical) {
                        let clearance = (right + gap - x - ink[0]).max(0.);
                        shift += clearance;
                        x += clearance;
                    }
                    prev_ruby = Some(x + (ink[0] + ink[2]));
                    prev_optical = align_ink;
                }
            }
            let left = b[0] + shift;
            prev_right = b[0] + b[2];
            let body_top = hosts
                .iter()
                .filter_map(|c| c.ink.map(|r| r[1] - c.edge(o)))
                .reduce(f64::min)
                .unwrap_or(b[1]);
            for c in hosts {
                c.move_group(shift, 0.);
            }
            let bottom = readings
                .iter()
                .flat_map(|r| {
                    r.row.cells.iter().filter_map(move |c| {
                        c.ink
                            .map(|i| i[1] + i[3] + c.edge(o) - r.row.bounds[1] - r.row.bounds[3])
                    })
                })
                .reduce(f64::max)
                .unwrap_or(0.);
            let row_bottom = body_top - o.ruby_gap - bottom;
            for r in readings {
                let dx = left + offset;
                let dy = row_bottom - r.row.bounds[1] - r.row.bounds[3];
                for c in &mut r.row.cells {
                    c.move_group(dx, common.map_or(dy, |y| y - c.baseline));
                }
                if common.is_some() {
                    r.row.bounds()
                } else {
                    r.row.bounds[0] += dx;
                    r.row.bounds[1] += dy;
                }
            }
        }
        self.body.bounds();
        if o.right_to_left {
            let axis = center(self.body.bounds);
            self.body.reflect(axis);
            for r in &mut self.readings {
                r.row.reflect(axis);
            }
        }
        let bounds = union(
            std::iter::once(self.body.bounds).chain(self.readings.iter().map(|r| r.row.bounds)),
        )
        .unwrap();
        Ok(bounds)
    }
    fn metrics(&self, bounds: Rect) -> [f64; 4] {
        let Some(first) = self.body.cells.first() else {
            return [bounds[1], 0., bounds[3], 0.];
        };
        crate::pages::metrics::horizontal(
            [self.body.bounds[1], self.body.bounds[3]],
            [bounds[1], bounds[3]],
            first.baseline,
            [self.options.reserved_border, self.options.secondary_width],
            self.body.cells.iter().map(|c| c.border),
            self.readings
                .iter()
                .flat_map(|r| &r.row.cells)
                .map(|c| [c.bounds[1], c.border]),
        )
    }

    fn plan(mut self) -> Result<Value, &'static str> {
        let bounds = self.arrange()?;
        let source_units: Vec<_> = self
            .body
            .cells
            .iter()
            .map(|c| {
                let units = crate::text_bounds::ranges::candidates(
                    &self.units,
                    [c.start, c.end],
                    |u| [u.start, u.end],
                    true,
                );
                [units.start, units.end]
            })
            .collect();
        Ok(json!({
            "body": self.body.result(),
            "readings": self.readings.iter().map(|r| r.row.result()).collect::<Vec<_>>(),
            "bounds": bounds,
            "rowMetrics": self.metrics(bounds),
            "sourceUnitRanges": source_units,
        }))
    }
}

/// # Safety
/// Input spans len JSON bytes and out is writable. Free the returned status-prefixed bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_ruby_layout(ptr: *const u8, len: usize, out: *mut usize) -> *mut u8 {
    let result = serde_json::from_slice::<Layout>(std::slice::from_raw_parts(ptr, len))
        .map_err(|e| e.to_string())
        .and_then(|r| r.plan().map_err(str::to_owned));
    super::ass::response(result, &mut *out)
}
