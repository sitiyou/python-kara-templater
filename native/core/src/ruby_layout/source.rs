//! Layout a timed ASS lyric event with host-selected primary and reading fonts.
pub(crate) use crate::unit_timing::clock::Clock;
mod guides;
pub(crate) mod structured;
use super::{Cell, Layout, Options, Reading, Rect, Row, Unit};
use crate::path::Contour;
use crate::{
    cells, event_text,
    font::{lyric_clusters, Font},
    lyrics, unit_timing,
};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::{rc::Rc, slice};

fn percent() -> f64 {
    100.
}
fn soft_break() -> String {
    " ".into()
}

#[derive(Clone, Deserialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct Style {
    pub(crate) size: f64,
    #[serde(default = "percent")]
    pub(crate) scale_x: f64,
    #[serde(default = "percent")]
    pub(crate) scale_y: f64,
    #[serde(default)]
    pub(crate) spacing: f64,
    #[serde(default)]
    pub(crate) border: f64,
    #[serde(default)]
    pub(crate) italic: bool,
    #[serde(default)]
    pub(crate) bold: bool,
    #[serde(default)]
    pub(crate) palt: bool,
}
impl Style {
    fn options(&self) -> [f64; 6] {
        [self.size, self.scale_x, self.scale_y, self.spacing, 0., 0.]
    }
}
#[derive(Clone, Deserialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct Request {
    #[serde(default)]
    text: String,
    #[serde(default)]
    start: f64,
    #[serde(default)]
    end: f64,
    #[serde(flatten)]
    pub(crate) style: Style,
    ruby_style: Option<Style>,
    #[serde(default)]
    guide_symbols: Rc<guides::Guides>,
    #[serde(default)]
    vertical: bool,
    cell_width: Option<f64>,
    cell_height: Option<f64>,
    ruby_width: Option<f64>,
    #[serde(default)]
    record: isize,
    #[serde(default = "soft_break")]
    pub(crate) soft_break: String,
    #[serde(default)]
    space_width_percent: u32,
    #[serde(default)]
    allow_biting: bool,
    #[serde(default)]
    reading_wipes: bool,
    reverse_wipe: Option<bool>,
    #[serde(default)]
    reverse_timing: bool,
    #[serde(flatten)]
    options: Options,
}

impl Request {
    fn validate_interval(&self) -> Result<(), String> {
        if self.start < 0. || self.end <= self.start {
            return Err("invalid source event interval".into());
        }
        Ok(())
    }
    pub(crate) fn reading_style(&self) -> Style {
        self.ruby_style.clone().unwrap_or_else(|| Style {
            size: self.style.size / 2.,
            border: self.style.border / 2.,
            ..self.style.clone()
        })
    }
}

#[derive(Serialize)]
pub(crate) struct PlacedCell {
    #[serde(skip)]
    pub(crate) baseline_pivot: [f64; 2],
    #[serde(skip)]
    pub(crate) guide: Option<Rc<Vec<Contour>>>,
    pub text: String,
    pub position: [f64; 2],
    pub rotation: f64,
    pub italic: bool,
    pub unit: Option<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub timing: Option<[f64; 2]>,
    pub(crate) start: usize,
    pub(crate) end: usize,
    pub(crate) bounds: Rect,
    pub(crate) ink: Option<Rect>,
    border: f64,
    pub(crate) baseline: f64,
    #[serde(skip)]
    pub(crate) font_advance: Option<f64>,
    #[serde(skip)]
    pub(crate) slot: usize,
    gap: f64,
    pub(crate) em: f64,
}
impl PlacedCell {
    pub(crate) fn local_center(&self, style: &Style) -> [f64; 2] {
        let [x, _, w, h] = self.bounds;
        [
            (x + w / 2. - self.position[0]) / (style.scale_x / 100.),
            h / (style.scale_y / 100.) / 2.,
        ]
    }
    pub(crate) fn guide_sweep(
        &self,
        range: [usize; 2],
        slope: f64,
        pivot: f64,
        style: &Style,
    ) -> Option<[f64; 2]> {
        let path = self
            .guide
            .as_ref()
            .filter(|_| slope != 0. && range == [self.start, self.end])?;
        let [l, w] = crate::path::guide::project(path, slope, pivot);
        let [sx, sy] = [style.scale_x / 100., style.scale_y / 100.];
        let border = style.border * (slope * sx / sy).hypot(1.);
        Some([self.position[0] + l * sx - border, w * sx + 2. * border])
    }
    pub(crate) fn scale(&self, style: &Style) -> [f64; 2] {
        if self.guide.is_some() {
            [1., 1.]
        } else {
            [style.scale_x / 100., style.scale_y / 100.]
        }
    }
}
#[derive(Serialize)]
pub(crate) struct PlacedRow {
    pub cells: Vec<PlacedCell>,
    pub bounds: Rect,
    pub(crate) text: String,
}
#[derive(Serialize)]
pub(crate) struct PlacedReading {
    pub unit: usize,
    pub segment: usize,
    source: [usize; 2],
    #[serde(flatten)]
    pub row: PlacedRow,
}
#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub(crate) struct EventLayout {
    pub bounds: Rect,
    pub row_metrics: [f64; 4],
    pub em: f64,
    pub body: PlacedRow,
    pub readings: Vec<PlacedReading>,
    pub clocks: Vec<Clock>,
    pub(crate) projection: lyrics::Body,
    pub cues: Value,
}
impl PlacedRow {
    pub(crate) fn measured(&self) -> Vec<crate::text_bounds::Cell> {
        self.cells
            .iter()
            .map(|c| crate::text_bounds::Cell {
                first: c.start as f64,
                stop: c.end as f64,
                bounds: c.bounds,
                ink: c.ink.unwrap_or([0.; 4]),
                has_ink: f64::from(c.ink.is_some()),
                clearance: c.gap,
                border: c.border,
            })
            .collect()
    }
}
impl EventLayout {
    pub(crate) fn range(&self, unit: usize) -> [usize; 2] {
        let (start, end, _) = &self.projection.units[unit];
        [*start, *end]
    }
    pub(crate) fn reading_wipes(&mut self, request: &Request) -> Result<(), &'static str> {
        if !request.reading_wipes {
            return Ok(());
        }
        let rtl = request.options.right_to_left && !request.vertical;
        let cells = self.body.measured();
        let flags = u32::from(request.space_width_percent != 0)
            | u32::from(rtl) << 1
            | u32::from(
                request
                    .reverse_wipe
                    .unwrap_or(rtl != request.reverse_timing),
            ) << 2;
        let length = self.body.text.chars().count();
        let projection =
            unit_timing::clock::Projection::new(&cells, length, flags, request.vertical);
        for (unit, clock) in self.projection.units.iter().zip(&mut self.clocks) {
            let (a, b, segments) = unit;
            let has_reading = segments
                .iter()
                .any(|(_, r)| r.is_some_and(|(s, t, _)| s < t));
            projection.apply(clock, [*a, *b], has_reading)?;
        }
        Ok(())
    }
    pub(crate) fn segments(&self, unit: usize) -> &[lyrics::Segment] {
        &self.projection.units[unit].2
    }
    pub(crate) fn has_reading(&self, unit: usize) -> bool {
        self.projection.units[unit]
            .2
            .iter()
            .any(|(_, r)| r.is_some())
    }
    pub(crate) fn segment_start(&self, unit: usize, segment: usize) -> f64 {
        self.projection.units[unit].2[segment].0 .3
    }
}
struct Glyph {
    baseline: f64,
    guide: Option<Rc<Vec<Contour>>>,
    advance: Option<f64>,
    text: String,
    position: [f64; 2],
    gap: f64,
    em: f64,
    rotation: f64,
}
struct SourceRow {
    glyphs: Vec<Glyph>,
    text: String,
}
impl SourceRow {
    fn measure(
        text: String,
        style: &Style,
        fonts: &[&Font],
        request: &Request,
        is_body: bool,
    ) -> Result<(Self, Row), String> {
        let opts = style.options();
        let flags = u32::from(style.palt && !request.vertical)
            | u32::from(style.italic) << 3
            | u32::from(style.bold) << 6;
        if request
            .guide_symbols
            .keys()
            .copied()
            .any(crate::ass::whitespace)
        {
            return Err("each vector guide marker must be one nonblank character".into());
        }
        let guides = is_body
            .then_some(request.guide_symbols.as_ref())
            .filter(|g| !g.is_empty());
        let mut row = Row {
            bounds: [0.; 4],
            cells: Vec::new(),
        };
        let mut glyphs = Vec::new();
        let (mut source_offset, mut x) = (0, 0.);
        for (part, marker) in guides::parts(&text, guides) {
            let ([width, height, descent, _], clusters) =
                lyric_clusters(fonts, if marker { "M" } else { part }, opts, flags)?;
            for mut c in clusters {
                c.bounds[0] += x;
                if let Some(ink) = &mut c.ink {
                    ink[0] += x;
                }
                let sy = style.scale_y / 100.;
                glyphs.push(Glyph {
                    baseline: (height - descent) / sy,
                    advance: None,
                    text: if marker { part } else { c.text }.into(),
                    guide: None,
                    position: [c.bounds[0] + c.pen[0], c.bounds[1] + c.pen[1]],
                    gap: 0.,
                    em: style.size * c.em_ratio,
                    rotation: 0.,
                });
                row.cells.push(Cell {
                    start: source_offset + c.start,
                    end: source_offset + c.end,
                    bounds: c.bounds,
                    ink: c.ink,
                    border: style.border,
                    baseline: c.bounds[1] + ((height - descent) / sy) * sy,
                    italic_scale: c.italic.then_some([style.scale_x / 100., sy]),
                    placement: [0.; 5],
                });
            }
            source_offset += part.chars().count();
            x += width;
        }
        row.bounds();
        let o = &request.options;
        let gap = if is_body { o.min_outline_gap } else { None };
        let percent = request.space_width_percent;
        let before_gap = gap.filter(|_| guides.is_none());
        if !request.vertical && (percent != 0 || before_gap.is_some()) {
            Self::space(&mut row, &mut glyphs, style, request, percent, before_gap);
        }
        if let Some(guides) = guides {
            guides::replace(&mut row, &mut glyphs, style, guides)?;
            if !request.vertical && gap.is_some() {
                Self::space(&mut row, &mut glyphs, style, request, 0, gap);
            }
        }
        Ok((Self { text, glyphs }, row))
    }
    fn space(
        row: &mut Row,
        glyphs: &mut [Glyph],
        style: &Style,
        request: &Request,
        percent: u32,
        gap: Option<f64>,
    ) {
        let o = &request.options;
        let sx = style.scale_x / 100.;
        let input: Vec<_> = row
            .cells
            .iter()
            .zip(glyphs.iter())
            .map(|(c, g)| {
                let kind = if g.text == " " {
                    0.
                } else if g.text.chars().count() == 1 {
                    1.
                } else {
                    2.
                };
                c.spacing_input(g.em * sx, style.spacing * sx, kind)
            })
            .collect();
        let mut placed = vec![cells::Positioned::default(); input.len()];
        cells::position(
            &input,
            &mut placed,
            row.bounds[0],
            cells::Spacing {
                percent,
                allow_biting: request.allow_biting,
                gap: gap.unwrap_or(-1.),
                reserved: o.reserved_border,
                secondary: o.secondary_width,
                rtl: o.right_to_left,
            },
        );
        for ((c, g), p) in row.cells.iter_mut().zip(glyphs.iter_mut()).zip(placed) {
            c.space(&mut g.position, &p, percent != 0);
            if percent != 0 {
                g.advance = Some(p.advance);
            }
            g.gap = p.clearance;
        }
        row.bounds();
    }
    fn placed(self, row: &Row, rtl: bool, vertical: bool, style: &Style) -> PlacedRow {
        let cells = self
            .glyphs
            .into_iter()
            .zip(&row.cells)
            .map(|(g, c)| {
                let (position, gap) = c.placed(g.position, g.gap, rtl);
                PlacedCell {
                    baseline_pivot: [
                        if vertical {
                            0.
                        } else {
                            (c.bounds[0] - position[0]) / (style.scale_x / 100.)
                        },
                        g.baseline,
                    ],
                    text: g.text,
                    guide: g.guide,
                    rotation: g.rotation,
                    italic: c.italic_scale.is_some(),
                    start: c.start,
                    end: c.end,
                    bounds: c.bounds,
                    ink: c.ink,
                    border: c.border,
                    baseline: c.baseline + c.placement[3],
                    font_advance: g.advance,
                    gap,
                    em: g.em,
                    position,
                    unit: None,
                    timing: None,
                    slot: 0,
                }
            })
            .collect();
        PlacedRow {
            text: self.text,
            cells,
            bounds: row.bounds,
        }
    }
}

struct SourceReading {
    row: SourceRow,
    segment: usize,
    source: [usize; 2],
    clock: Vec<[f64; 2]>,
}
fn vertical_cells(source: &SourceRow, row: &Row) -> Vec<crate::vertical::Cell> {
    source
        .glyphs
        .iter()
        .zip(&row.cells)
        .map(|(g, c)| crate::vertical::Cell {
            text: g.text.clone(),
            start: c.start,
            end: c.end,
            position: g.position,
            ink: c.ink,
            advance: if g.guide.is_some() { 0. } else { c.bounds[2] },
            ascent: c.baseline - c.bounds[1],
            guide: g.guide.is_some(),
        })
        .collect()
}
fn apply_column(source: &mut SourceRow, row: &mut Row, places: Vec<crate::vertical::Placed>) {
    for ((c, g), p) in row.cells.iter_mut().zip(&mut source.glyphs).zip(places) {
        c.baseline = p.bounds[1] + (c.baseline - c.bounds[1]);
        c.bounds = p.bounds;
        c.ink = p.ink;
        g.position = p.position;
        g.rotation = p.rotation;
    }
    row.bounds();
}

fn column(
    request: &Request,
    body: &mut SourceRow,
    rows: &mut Layout,
    readings: &mut [SourceReading],
    fonts: &[&Font],
    ruby_fonts: &[&Font],
    ruby_style: &Style,
) -> Result<Rect, String> {
    let Some(first) = rows.body.cells.first() else {
        return Ok(rows.body.bounds);
    };
    let ascent = first.baseline - first.bounds[1];
    let height = request.cell_height.unwrap_or_else(|| {
        (ascent.round_ties_even() + (first.bounds[3] - ascent).round_ties_even()).max(1.)
    });
    let width = |requested, faces: &[&Font], style: &Style, fallback| -> Result<f64, String> {
        if let Some(width) = requested {
            return Ok(width);
        }
        Ok(crate::font::extents(faces, "永", style.options())?
            .map(|m| m[0])
            .map(f64::round_ties_even)
            .filter(|&v| v != 0.)
            .unwrap_or(fallback))
    };
    let host_style = if body.glyphs[0].guide.is_some() {
        Style {
            scale_x: 100.,
            scale_y: 100.,
            ..request.style.clone()
        }
    } else {
        request.style.clone()
    };
    let cell_width = width(request.cell_width, fonts, &host_style, height)?;
    let ruby_width = if let Some(c) = rows.readings.iter().flat_map(|r| &r.row.cells).next() {
        width(
            request.ruby_width,
            ruby_fonts,
            ruby_style,
            c.bounds[3].round_ties_even(),
        )?
    } else {
        0.
    };
    let plan = crate::vertical::Layout {
        body: vertical_cells(body, &rows.body),
        cell_width,
        cell_height: height,
        ruby_width,
        ruby_gap: request.options.ruby_gap,
        readings: rows
            .readings
            .iter()
            .zip(readings.iter())
            .map(|(r, s)| {
                let u = &rows.units[r.unit];
                crate::vertical::Reading {
                    start: u.start,
                    end: u.end,
                    cells: vertical_cells(&s.row, &r.row),
                }
            })
            .collect(),
    }
    .plan()?;
    apply_column(body, &mut rows.body, plan.body);
    for ((r, s), p) in rows
        .readings
        .iter_mut()
        .zip(readings.iter_mut())
        .zip(plan.readings)
    {
        if let Some(cells) = p {
            apply_column(&mut s.row, &mut r.row, cells);
        }
    }
    Ok(super::union(
        std::iter::once(rows.body.bounds).chain(rows.readings.iter().map(|r| r.row.bounds)),
    )
    .unwrap())
}

fn layout(
    mut request: Request,
    fonts: &[&Font],
    ruby_fonts: &[&Font],
) -> Result<EventLayout, String> {
    let bound = event_text::bind((
        std::mem::take(&mut request.text),
        std::mem::take(&mut request.soft_break),
        request.record,
        "Default".into(),
        Vec::new(),
        true,
    ))?;
    project(request, bound, fonts, ruby_fonts)
}

fn project(
    request: Request,
    bound: Value,
    fonts: &[&Font],
    ruby_fonts: &[&Font],
) -> Result<EventLayout, String> {
    let mut chars = Vec::new();
    for r in bound["runs"].as_array().unwrap() {
        chars.extend(r[0].as_str().unwrap().chars())
    }
    let tags: Vec<_> = bound["timing"]
        .as_array()
        .unwrap()
        .iter()
        .map(|t| (t[0].as_u64().unwrap() as usize, t[2].as_f64().unwrap()))
        .collect();
    let cues: Vec<_> = bound["cues"]
        .as_array()
        .unwrap()
        .iter()
        .map(|c| {
            (
                c[0].as_str().unwrap().to_owned(),
                c[2].as_u64().unwrap() as usize,
            )
        })
        .collect();
    request.validate_interval()?;
    if chars.iter().any(|c| matches!(c, '\r' | '\n')) {
        return Err("multiline lyric layout is not yet supported".into());
    }
    let spans = lyrics::resolve(&tags, chars.len(), request.start)?;
    let projected = lyrics::project(&chars, &spans, &cues, &request.record.to_string(), true)?;
    let body_text = projected
        .slices
        .iter()
        .flat_map(|&[a, b, ..]| chars[a..b].iter())
        .collect();
    let readings = projected
        .units
        .iter()
        .map(|(_, _, segments)| {
            segments
                .iter()
                .map(|(_, r)| r.map(|(a, b, _)| chars[a..b].iter().collect()))
                .collect()
        })
        .collect();
    measure(
        request,
        fonts,
        ruby_fonts,
        Projected {
            body_text,
            readings,
            projection: projected,
            repeat: Vec::new(),
            cues: bound["cues"].clone(),
        },
    )
}

struct Projected {
    body_text: String,
    readings: Vec<Vec<Option<String>>>,
    projection: lyrics::Body,
    repeat: Vec<bool>,
    cues: Value,
}
impl Projected {
    fn reverse_timing(&mut self) {
        let units: Vec<_> = self
            .projection
            .units
            .iter()
            .zip(&self.readings)
            .enumerate()
            .map(|(i, ((start, end, segments), labels))| {
                (
                    *start < *end,
                    self.repeat.get(i).copied().unwrap_or(false),
                    segments
                        .iter()
                        .zip(labels)
                        .map(|((s, _), r)| (s.3, s.4, r.clone()))
                        .collect(),
                )
            })
            .collect();
        for (((_, _, segments), labels), windows) in self
            .projection
            .units
            .iter_mut()
            .zip(&mut self.readings)
            .zip(unit_timing::reverse(&units))
        {
            if segments.len() != windows.len() {
                let stop = segments.last().unwrap().0 .2;
                segments.truncate(1);
                segments[0].0 .2 = stop;
            }
            labels.clear();
            for ((s, reading), [start, end]) in segments.iter_mut().zip(windows) {
                (s.3, s.4) = (start, end);
                *reading = None;
                labels.push(None);
            }
        }
    }
}
fn measure(
    request: Request,
    fonts: &[&Font],
    ruby_fonts: &[&Font],
    mut input: Projected,
) -> Result<EventLayout, String> {
    if request.reverse_timing {
        input.reverse_timing();
    }
    let Projected {
        body_text,
        readings: labels,
        projection: projected,
        repeat,
        cues,
    } = input;
    if request.style.border < 0. || request.ruby_style.as_ref().is_some_and(|s| s.border < 0.) {
        return Err("negative primary border".into());
    }
    if request.space_width_percent != 0 && !(10..=100).contains(&request.space_width_percent) {
        return Err("space width must be between 10 and 100 percent".into());
    }
    request.validate_interval()?;
    if body_text.contains(['\r', '\n'])
        || labels
            .iter()
            .flatten()
            .flatten()
            .any(|r| r.contains(['\r', '\n']))
    {
        return Err("multiline lyric layout is not yet supported".into());
    }
    let (mut body, body_row) =
        SourceRow::measure(body_text, &request.style, fonts, &request, true)?;
    let ruby_style = request.reading_style();
    let mut readings = Vec::new();
    let mut source_readings = Vec::new();
    let mut units = Vec::new();
    let mut clocks = Vec::new();
    for (ui, &(start, end, ref segments)) in projected.units.iter().enumerate() {
        let notes: Vec<_> = segments
            .iter()
            .zip(&labels[ui])
            .map(|((s, _), label)| (s.3, s.4, label.clone()))
            .collect();
        let onset = notes
            .iter()
            .find(|n| {
                n.2.as_ref()
                    .is_some_and(|s| !s.trim_matches(crate::ass::whitespace).is_empty())
            })
            .map(|n| n.0);
        let mut join = None;
        let mut spill = false;
        for (si, (s, r)) in segments.iter().enumerate() {
            let Some((a, b, mode)) = *r else { continue };
            spill |= mode == "spill";
            if a == b {
                continue;
            }
            join.get_or_insert(mode == "join");
            let (row, measured) = SourceRow::measure(
                labels[ui][si].clone().unwrap(),
                &ruby_style,
                ruby_fonts,
                &request,
                false,
            )?;
            let clock = unit_timing::reading(s.3, s.4, measured.cells.len(), onset, request.end);
            readings.push(Reading {
                unit: ui,
                row: measured,
            });
            source_readings.push(SourceReading {
                row,
                segment: si,
                source: [a, b],
                clock,
            });
        }
        units.push(Unit {
            start,
            end,
            join: join.unwrap_or(false),
            spill,
        });
        clocks.push(Clock::new(&notes, repeat.get(ui).copied().unwrap_or(false)));
    }
    let rtl = request.options.right_to_left && !request.vertical;
    let mut geometry = Layout {
        body: body_row,
        readings,
        units,
        options: request.options.clone(),
    };
    let bounds = if request.vertical {
        column(
            &request,
            &mut body,
            &mut geometry,
            &mut source_readings,
            fonts,
            ruby_fonts,
            &ruby_style,
        )?
    } else {
        geometry.arrange()?
    };
    let mut body = body.placed(&geometry.body, rtl, request.vertical, &request.style);
    let mut ui = 0;
    for (out, c) in body.cells.iter_mut().zip(&geometry.body.cells) {
        while ui < geometry.units.len() && geometry.units[ui].end <= c.start {
            ui += 1;
        }
        out.unit = geometry
            .units
            .get(ui)
            .filter(|u| u.start <= c.start && c.end <= u.end)
            .map(|_| ui);
    }
    let metrics = if request.vertical {
        [bounds[1], 0., bounds[3], 0.]
    } else {
        geometry.metrics(bounds)
    };
    let em = body.cells.first().map_or(bounds[3], |g| g.em);
    let mut readings: Vec<PlacedReading> = source_readings
        .into_iter()
        .zip(geometry.readings)
        .map(|(s, r)| {
            let mut row = s.row.placed(&r.row, rtl, request.vertical, &ruby_style);
            for (cell, time) in row.cells.iter_mut().zip(s.clock) {
                cell.timing = Some(time);
            }
            PlacedReading {
                unit: r.unit,
                segment: s.segment,
                source: s.source,
                row,
            }
        })
        .collect();
    for (slot, c) in body
        .cells
        .iter_mut()
        .chain(readings.iter_mut().flat_map(|r| &mut r.row.cells))
        .enumerate()
    {
        c.slot = slot;
    }
    let mut event = EventLayout {
        bounds,
        row_metrics: metrics,
        em,
        body,
        readings,
        projection: projected,
        clocks,
        cues,
    };
    event.reading_wipes(&request)?;
    Ok(event)
}

pub(crate) fn bound_event(
    options: &Request,
    event: Value,
    record: usize,
    timing: [f64; 2],
    body: &[&Font],
    reading: &[&Font],
) -> Result<EventLayout, String> {
    let mut request = options.clone();
    request.record = record as isize;
    [request.start, request.end] = timing;
    project(request, event, body, reading)
}

/// # Safety
/// Input spans len JSON bytes. fonts contains count live font handles, split by body_count.
/// Free the status-prefixed return with kara_free_bytes.
#[no_mangle]
pub unsafe extern "C" fn kara_layout_ass_event(
    ptr: *const u8,
    len: usize,
    out: *mut usize,
    fonts: *const &Font,
    count: usize,
    body_count: usize,
) -> *mut u8 {
    let result = serde_json::from_slice::<Request>(slice::from_raw_parts(ptr, len))
        .map_err(|e| e.to_string())
        .and_then(|r| {
            if body_count == 0 || body_count > count {
                return Err("invalid source font stack".into());
            }
            let (body, reading) = slice::from_raw_parts(fonts, count).split_at(body_count);
            layout(r, body, if reading.is_empty() { body } else { reading })
        });
    crate::ass::response(result, &mut *out)
}
